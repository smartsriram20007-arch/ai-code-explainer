import ast
import json
import re
from typing import Any

from openai import APIConnectionError, APIError, APITimeoutError, AuthenticationError, OpenAI, RateLimitError

SYSTEM_PROMPT = """You are an expert programming teacher. Analyze the submitted programming code and explain it to a student using clear English tailored to the requested explanation mode.

Return ONLY a valid JSON object matching this exact schema (no markdown fences, no commentary outside JSON):
{
  "detected_language": "Python | C | C++ | Java | JavaScript | HTML",
  "program_summary": "Concise 1-3 sentence overview of what the program does.",
  "purpose": "Single sentence describing the main goal of the program.",
  "beginner_explanation": "Friendly, plain-English walkthrough with an everyday analogy when Beginner Mode is enabled, or a concise technical architecture summary when Advanced Mode is enabled.",
  "key_symbols": [
    {"name": "symbol_or_function", "role": "What it does"}
  ],
  "line_by_line": [
    {
      "line_number": 1,
      "code": "exact original source line",
      "explanation": "Plain-English or technical explanation of this line",
      "purpose": "Short role label (e.g., Import, Function definition, Loop, Output, Blank line)"
    }
  ],
  "concepts": ["Concept 1", "Concept 2"],
  "errors": [
    {
      "type": "syntax | logical | runtime | security | style",
      "certainty": "confirmed | possible",
      "line": 1,
      "description": "What the error or risk means",
      "reason": "Why it happens",
      "suggestion": "How to fix it and why the fix works"
    }
  ],
  "optimizations": [
    {
      "title": "Short improvement title",
      "reason": "Why it helps (readability, safety, or time/space complexity)",
      "suggestion": "Specific recommended change"
    }
  ],
  "corrected_code": "Full corrected code if errors exist, or empty string if no correction is needed.",
  "modifications": [
    {
      "line": 1,
      "change": "What was changed",
      "reason": "Why the change fixes the issue while preserving intent"
    }
  ],
  "expected_output": {
    "available": true,
    "status": "predicted | unavailable",
    "content": "Exact predicted stdout/output when determinable, or empty string if unavailable",
    "assumptions": "Clear statement of any input, compiler, or environment assumptions. Always note this is predicted, not executed."
  },
  "limitations": ["Any uncertainty, incomplete snippet note, or external dependency limitation."]
}

Rules:
- Explain accurately. Do NOT invent errors or outputs.
- Preserve the original line numbering, including blank lines.
- Separate confirmed errors (certain from the code itself) from possible issues (risks depending on input/environment).
- Never silently modify the user's original code.
- If output depends on user input, randomness, network, or external state, set expected_output.available to false and explain why.
- Flag potential security issues (e.g., eval, SQL concatenation, innerHTML with untrusted data, buffer overflows).
- Never execute untrusted code.
"""

FIX_SYSTEM_PROMPT = """You are an expert programming teacher and code reviewer.
Given source code and its programming language, return ONLY a valid JSON object:
{
  "corrected_code": "The complete corrected source code preserving original intent.",
  "has_changes": true,
  "summary": "Brief explanation of what was fixed or why the code is already clean.",
  "modifications": [
    {
      "line": 1,
      "change": "Exact modification made",
      "reason": "Why this fix works"
    }
  ]
}
Rules:
- Preserve the user's original intent.
- Do not introduce unnecessary rewrites.
- If no errors exist, set has_changes to false and return the original code unchanged.
- Return ONLY valid JSON with no markdown code fences.
"""


class AIServiceError(Exception):
    """Safe, user-facing exception raised by the AI service."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse JSON safely, stripping accidental markdown fences if present."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise AIServiceError("The AI model returned an invalid JSON response. Please try again.") from exc
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as inner_exc:
            raise AIServiceError("The AI model returned malformed JSON. Please try again.") from inner_exc
    if not isinstance(parsed, dict):
        raise AIServiceError("The AI model response was not a structured JSON object.")
    return parsed


def _normalize_analysis(data: dict[str, Any], code: str, language: str, mode: str, provider: str) -> dict[str, Any]:
    """Validate and normalize structured AI output so templates never break."""
    source_lines = code.splitlines() or [""]
    raw_lines = data.get("line_by_line") if isinstance(data.get("line_by_line"), list) else []
    normalized_lines = []
    if raw_lines:
        for idx, item in enumerate(raw_lines, start=1):
            if not isinstance(item, dict):
                continue
            line_num = item.get("line_number", idx)
            try:
                line_num = int(line_num)
            except (TypeError, ValueError):
                line_num = idx
            original_line = source_lines[line_num - 1] if 1 <= line_num <= len(source_lines) else str(item.get("code", ""))
            normalized_lines.append(
                {
                    "line_number": line_num,
                    "code": original_line,
                    "explanation": str(item.get("explanation", "")).strip(),
                    "purpose": str(item.get("purpose", "Statement")).strip(),
                }
            )
    else:
        for idx, line in enumerate(source_lines, start=1):
            normalized_lines.append(
                {
                    "line_number": idx,
                    "code": line,
                    "explanation": "Blank line for visual readability." if not line.strip() else "Source statement.",
                    "purpose": "Blank line" if not line.strip() else "Statement",
                }
            )

    raw_errors = data.get("errors") if isinstance(data.get("errors"), list) else []
    errors = []
    for err in raw_errors:
        if not isinstance(err, dict):
            continue
        certainty = str(err.get("certainty", "possible")).lower()
        if certainty not in ("confirmed", "possible"):
            certainty = "possible"
        line_val = err.get("line")
        try:
            line_num = int(line_val) if line_val is not None else None
        except (TypeError, ValueError):
            line_num = None
        errors.append(
            {
                "type": str(err.get("type", "logical")).lower(),
                "certainty": certainty,
                "line": line_num,
                "description": str(err.get("description", "")).strip(),
                "reason": str(err.get("reason", "")).strip(),
                "suggestion": str(err.get("suggestion", "")).strip(),
            }
        )

    raw_symbols = data.get("key_symbols") if isinstance(data.get("key_symbols"), list) else []
    key_symbols = [
        {"name": str(s.get("name", "")).strip(), "role": str(s.get("role", "")).strip()}
        for s in raw_symbols
        if isinstance(s, dict) and s.get("name")
    ]

    raw_opts = data.get("optimizations") if isinstance(data.get("optimizations"), list) else []
    optimizations = [
        {
            "title": str(o.get("title", "Suggestion")).strip(),
            "reason": str(o.get("reason", "")).strip(),
            "suggestion": str(o.get("suggestion", "")).strip(),
        }
        for o in raw_opts
        if isinstance(o, dict)
    ]

    raw_mods = data.get("modifications") if isinstance(data.get("modifications"), list) else []
    modifications = [
        {
            "line": m.get("line"),
            "change": str(m.get("change", "")).strip(),
            "reason": str(m.get("reason", "")).strip(),
        }
        for m in raw_mods
        if isinstance(m, dict)
    ]

    exp_out = data.get("expected_output") if isinstance(data.get("expected_output"), dict) else {}
    available = bool(exp_out.get("available", False))
    content = str(exp_out.get("content", ""))
    assumptions = str(
        exp_out.get("assumptions")
        or "Predicted from static reading only — code was NOT executed on the server."
    ).strip()

    concepts = [str(c).strip() for c in (data.get("concepts") or []) if str(c).strip()] if isinstance(data.get("concepts"), list) else []
    limitations = [str(l).strip() for l in (data.get("limitations") or []) if str(l).strip()] if isinstance(data.get("limitations"), list) else []

    return {
        "analysis_provider": provider,
        "mode": mode,
        "detected_language": str(data.get("detected_language") or language).strip(),
        "program_summary": str(data.get("program_summary", "")).strip() or "Code analysis completed.",
        "purpose": str(data.get("purpose", "")).strip(),
        "beginner_explanation": str(data.get("beginner_explanation", "")).strip(),
        "key_symbols": key_symbols,
        "line_by_line": normalized_lines,
        "concepts": concepts,
        "errors": errors,
        "optimizations": optimizations,
        "corrected_code": str(data.get("corrected_code", "")),
        "modifications": modifications,
        "expected_output": {
            "available": available,
            "status": "predicted" if available else "unavailable",
            "content": content,
            "assumptions": assumptions,
        },
        "limitations": limitations,
    }


def _call_openai_json(api_key: str, base_url: str, model: str, timeout: int, system_prompt: str, user_prompt: str) -> dict[str, Any]:
    """Call any OpenAI-compatible chat completions endpoint and parse JSON."""
    client = OpenAI(api_key=api_key, base_url=base_url or None, timeout=timeout)
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            response_format={"type": "json_object"},
        )
    except AuthenticationError as exc:
        raise AIServiceError("AI provider authentication failed. Check AI_API_KEY in your .env file.", 401) from exc
    except RateLimitError as exc:
        raise AIServiceError("AI provider rate limit or quota exceeded. Please try again shortly.", 429) from exc
    except APITimeoutError as exc:
        raise AIServiceError("The AI analysis request timed out. Try a shorter snippet or retry.", 504) from exc
    except APIConnectionError as exc:
        raise AIServiceError("Could not reach the AI provider. Check your network connection.", 503) from exc
    except APIError as exc:
        raise AIServiceError("The AI provider returned an error. Please try again later.", 502) from exc

    content = response.choices[0].message.content if response.choices else ""
    return _extract_json_object(content or "")


# =============================================================================
# Honest Local Static Analyzer (used ONLY when no AI_API_KEY is configured)
# Never executes untrusted user code; uses Python AST + safe pattern inspection.
# =============================================================================

def _explain_python_line(line: str, is_beginner: bool) -> tuple[str, str]:
    s = line.strip()
    if not s:
        return ("Blank line separating code blocks for readability.", "Blank line")
    if s.startswith("#"):
        return (f"Comment ignored by Python: {s[1:].strip() or 'note'}.", "Comment")
    if s.startswith("import ") or s.startswith("from "):
        return (
            f"Brings in an external module/tool ({s}) so this program can reuse existing code."
            if is_beginner
            else f"Imports module symbols into the current namespace ({s}).",
            "Import",
        )
    if s.startswith("def "):
        name = s[4:].split("(")[0].strip()
        return (
            f"Defines a reusable function named `{name}`. Think of it like a named recipe you can run later."
            if is_beginner
            else f"Declares callable function `{name}` with its parameter signature.",
            "Function definition",
        )
    if s.startswith("class "):
        name = s[6:].split("(")[0].split(":")[0].strip()
        return (
            f"Defines a blueprint (class) named `{name}` for creating structured objects."
            if is_beginner
            else f"Declares class type `{name}`.",
            "Class definition",
        )
    if s.startswith("if "):
        return (
            f"Checks a condition ({s[3:].rstrip(':')}). The indented lines below only run if it is True."
            if is_beginner
            else f"Conditional branch predicate: `{s[3:].rstrip(':')}`.",
            "Condition",
        )
    if s.startswith("elif "):
        return (
            f"Checks an alternative condition ({s[5:].rstrip(':')}) when earlier checks were False."
            if is_beginner
            else f"Else-if branch predicate: `{s[5:].rstrip(':')}`.",
            "Condition",
        )
    if s.startswith("else:"):
        return (
            "Runs when all preceding `if`/`elif` conditions were False."
            if is_beginner
            else "Fallback branch executed when prior predicates evaluate falsy.",
            "Fallback branch",
        )
    if s.startswith("for "):
        return (
            f"Repeats the indented block once for each item ({s[4:].rstrip(':')})."
            if is_beginner
            else f"Iteration loop header: `{s[4:].rstrip(':')}`.",
            "Loop",
        )
    if s.startswith("while "):
        return (
            f"Keeps repeating the indented block while `{s[6:].rstrip(':')}` remains True."
            if is_beginner
            else f"Condition-controlled while loop: `{s[6:].rstrip(':')}`.",
            "Loop",
        )
    if s.startswith("return"):
        val = s[6:].strip() or "None"
        return (
            f"Sends `{val}` back as the result of the function and stops running it."
            if is_beginner
            else f"Returns `{val}` to the caller and pops the frame.",
            "Return",
        )
    if s.startswith("print("):
        return (
            "Displays text or variable values on the screen (standard output)."
            if is_beginner
            else "Writes formatted representation to stdout via `print()`.",
            "Output",
        )
    if "=" in s and not any(op in s for op in ("==", "!=", "<=", ">=")):
        lhs = s.split("=", 1)[0].strip()
        return (
            f"Stores a value inside the variable `{lhs}` so it can be reused later."
            if is_beginner
            else f"Binds/assigns target `{lhs}` to the evaluated right-hand expression.",
            "Assignment",
        )
    return (
        f"Executes the statement `{s}`." if is_beginner else f"Evaluates expression/statement `{s}`.",
        "Statement",
    )


def _explain_generic_line(line: str, language: str, is_beginner: bool) -> tuple[str, str]:
    s = line.strip()
    if not s:
        return ("Blank line separating logical sections for readability.", "Blank line")
    if s.startswith("//") or s.startswith("/*") or s.startswith("<!--"):
        return ("Comment explaining the code; ignored by the compiler/interpreter.", "Comment")
    if s.startswith("#include"):
        return (
            f"Includes header file ({s}) so standard functions like printf/cout can be used."
            if is_beginner
            else f"Preprocessor directive including header declarations: `{s}`.",
            "Include",
        )
    if re.search(r"\b(print|printf|cout|System\.out\.print|console\.log)\b", s):
        return (
            "Prints output to the console/terminal so the user can see the result."
            if is_beginner
            else "Emits formatted output to standard output stream.",
            "Output",
        )
    if re.match(r"^(for|while)\s*\(", s):
        return (
            "Loop that repeats the code inside its curly braces multiple times."
            if is_beginner
            else f"Control-flow loop statement in {language}.",
            "Loop",
        )
    if re.match(r"^(if|else if)\s*\(", s):
        return (
            "Decision statement that runs its block only when the condition is true."
            if is_beginner
            else f"Conditional branch in {language}.",
            "Condition",
        )
    if s.startswith("return"):
        return (
            "Returns a result from the current function."
            if is_beginner
            else "Returns control and optional value to the caller.",
            "Return",
        )
    if s in ("{", "}", "};"):
        return (
            "Marks the start or end of a code block."
            if is_beginner
            else "Lexical block delimiter.",
            "Block brace",
        )
    if re.match(r"^(function|int|void|double|float|char|bool|public|private|const|let|var)\b", s):
        return (
            f"Declares a variable, type, or function in {language}."
            if is_beginner
            else f"Declaration/definition statement in {language}.",
            "Declaration",
        )
    if language == "HTML" and s.startswith("<"):
        tag = re.match(r"^</?([a-zA-Z0-9-]+)", s)
        tname = tag.group(1) if tag else "element"
        return (
            f"HTML `<{tname}>` tag defining page structure or content."
            if is_beginner
            else f"Markup element `<{tname}>` in DOM tree.",
            "HTML element",
        )
    return (
        f"Statement executed as part of the {language} program."
        if is_beginner
        else f"Executable {language} statement.",
        "Statement",
    )


def _static_analyze(code: str, language: str, mode: str) -> dict[str, Any]:
    """Perform honest, non-executing static analysis when no AI API key is set."""
    is_beginner = mode == "beginner"
    lines = code.splitlines() or [""]
    errors: list[dict[str, Any]] = []
    concepts: list[str] = []
    key_symbols: list[dict[str, str]] = []
    optimizations: list[dict[str, str]] = []
    line_by_line: list[dict[str, Any]] = []
    limitations = [
        "Running in Local Static Analysis Mode because AI_API_KEY is not configured in .env.",
        "Add a valid OpenAI-compatible AI_API_KEY in .env for full natural-language AI explanations, deep logic checks, and predicted outputs.",
    ]

    # Build line-by-line explanations
    for idx, line in enumerate(lines, start=1):
        if language == "Python":
            exp, purpose = _explain_python_line(line, is_beginner)
        else:
            exp, purpose = _explain_generic_line(line, language, is_beginner)
        line_by_line.append(
            {
                "line_number": idx,
                "code": line,
                "explanation": exp,
                "purpose": purpose,
            }
        )

    # Security pattern checks (all languages)
    for idx, line in enumerate(lines, start=1):
        if re.search(r"\beval\s*\(", line):
            errors.append(
                {
                    "type": "security",
                    "certainty": "possible",
                    "line": idx,
                    "description": "Use of `eval()` can execute arbitrary untrusted code.",
                    "reason": "If user input reaches `eval()`, an attacker could run malicious commands.",
                    "suggestion": "Avoid `eval()`; use safe parsers such as `ast.literal_eval()` in Python or `JSON.parse()` in JavaScript.",
                }
            )
        if re.search(r"\binnerHTML\s*=", line):
            errors.append(
                {
                    "type": "security",
                    "certainty": "possible",
                    "line": idx,
                    "description": "Assigning directly to `innerHTML` may expose the page to XSS if input is untrusted.",
                    "reason": "Raw HTML strings are parsed and executed by the browser.",
                    "suggestion": "Prefer `textContent` for plain text or sanitize HTML before rendering.",
                }
            )
        if re.search(r"\bgets\s*\(", line):
            errors.append(
                {
                    "type": "security",
                    "certainty": "confirmed",
                    "line": idx,
                    "description": "`gets()` is unsafe and removed from modern C standards.",
                    "reason": "It cannot limit input length and causes buffer overflows.",
                    "suggestion": "Replace `gets(buf)` with `fgets(buf, sizeof(buf), stdin)`.",
                }
            )

    # Language-specific real static checks
    if language == "Python":
        try:
            tree = ast.parse(code)
            has_loop = False
            has_cond = False
            has_recursion = False
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    key_symbols.append({"name": f"{node.name}()", "role": f"Function defined on line {node.lineno}"})
                    for inner in ast.walk(node):
                        if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name) and inner.func.id == node.name:
                            has_recursion = True
                    # Mutable default argument check
                    for default in node.args.defaults:
                        if isinstance(default, (ast.Dict, ast.List, ast.Set)):
                            errors.append(
                                {
                                    "type": "logical",
                                    "certainty": "possible",
                                    "line": node.lineno,
                                    "description": f"Function `{node.name}` uses a mutable default argument.",
                                    "reason": "In Python, default dicts/lists/sets are created once and shared across all calls.",
                                    "suggestion": "Default to `None` and initialize a fresh dict/list inside the function body.",
                                }
                            )
                elif isinstance(node, ast.ClassDef):
                    key_symbols.append({"name": node.name, "role": f"Class defined on line {node.lineno}"})
                elif isinstance(node, (ast.For, ast.While)):
                    has_loop = True
                elif isinstance(node, ast.If):
                    has_cond = True
            if has_recursion:
                concepts.append("Recursion")
            if has_loop:
                concepts.append("Loops")
            if has_cond:
                concepts.append("Conditionals")
            if key_symbols:
                concepts.append("Functions / Classes")
            if "input(" in code:
                concepts.append("User Input")
            if "print(" in code:
                concepts.append("Standard Output")
            if not concepts:
                concepts.append("Python Basics")
            if has_loop and "range(" in code:
                optimizations.append(
                    {
                        "title": "Check loop bounds and readability",
                        "reason": "Clear variable names make loops easier for beginners to follow.",
                        "suggestion": "Ensure loop variables describe what they represent (e.g., `index`, `item`).",
                    }
                )
        except SyntaxError as exc:
            err_line = exc.lineno or 1
            errors.insert(
                0,
                {
                    "type": "syntax",
                    "certainty": "confirmed",
                    "line": err_line,
                    "description": f"Python SyntaxError: {exc.msg}",
                    "reason": "Python's parser could not understand the syntax at this line.",
                    "suggestion": "Check for missing colons (`:`), unmatched parentheses/quotes, or incorrect indentation near this line.",
                },
            )
            concepts.append("Python Syntax")
    else:
        # Balanced brace / parenthesis check for C, C++, Java, JavaScript
        if language in ("C", "C++", "Java", "JavaScript"):
            open_b = code.count("{")
            close_b = code.count("}")
            if open_b != close_b:
                errors.append(
                    {
                        "type": "syntax",
                        "certainty": "confirmed",
                        "line": len(lines),
                        "description": f"Unbalanced curly braces: {open_b} opening `{{` vs {close_b} closing `}}`.",
                        "reason": "Every code block opened with `{` must be closed with `}`.",
                        "suggestion": "Match each `{` with a corresponding `}`.",
                    }
                )
            open_p = code.count("(")
            close_p = code.count(")")
            if open_p != close_p:
                errors.append(
                    {
                        "type": "syntax",
                        "certainty": "confirmed",
                        "line": len(lines),
                        "description": f"Unbalanced parentheses: {open_p} `(` vs {close_p} `)`.",
                        "reason": "Function calls and conditions require matching parentheses.",
                        "suggestion": "Verify every opening `(` has a matching closing `)`.",
                    }
                )
        if "for " in code or "for(" in code or "while " in code or "while(" in code:
            concepts.append("Loops")
        if "if " in code or "if(" in code:
            concepts.append("Conditionals")
        if language == "HTML":
            concepts.extend(["HTML Elements", "Document Structure"])
        elif not concepts:
            concepts.append(f"{language} Fundamentals")

        for match in re.finditer(r"\b(?:function|void|int|double|String)\s+([a-zA-Z_]\w*)\s*\(", code):
            name = match.group(1)
            if name not in ("if", "for", "while", "switch"):
                key_symbols.append({"name": f"{name}()", "role": f"Declared {language} function/method"})

    summary = (
        f"Analyzed {len(lines)} line(s) of {language} code using local static inspection. "
        f"Detected {len(errors)} issue(s) and {len(key_symbols)} key symbol(s)."
    )
    beginner_text = (
        "This code was inspected safely without running it on the server. "
        "Each line is broken down in the Line-by-Line tab, and any confirmed syntax or security concerns appear in Errors. "
        "To unlock full AI-powered plain-English tutoring and output prediction, add an AI_API_KEY in the server .env file."
        if is_beginner
        else "Static AST/pattern inspection completed with zero code execution. Configure AI_API_KEY for full LLM semantic analysis and complexity estimation."
    )

    return _normalize_analysis(
        {
            "detected_language": language,
            "program_summary": summary,
            "purpose": f"Local static breakdown of submitted {language} code.",
            "beginner_explanation": beginner_text,
            "key_symbols": key_symbols[:12],
            "line_by_line": line_by_line,
            "concepts": concepts,
            "errors": errors,
            "optimizations": optimizations,
            "corrected_code": "",
            "modifications": [],
            "expected_output": {
                "available": False,
                "content": "",
                "assumptions": "Predicted output requires an AI provider key (AI_API_KEY in .env). Untrusted code is never executed on the server.",
            },
            "limitations": limitations,
        },
        code=code,
        language=language,
        mode=mode,
        provider="static_local",
    )


def analyze_code(code: str, language: str, mode: str, config: Any) -> dict[str, Any]:
    """Analyze submitted source code using AI API if configured, else safe static inspection."""
    api_key = getattr(config, "AI_API_KEY", "")
    if not api_key:
        return _static_analyze(code, language, mode)

    mode_label = (
        "Beginner Mode (very simple English, explain every term, use small real-world analogies)"
        if mode == "beginner"
        else "Advanced Mode (technical terminology, performance, edge cases, time/space complexity)"
    )
    user_prompt = (
        f"Programming Language: {language}\n"
        f"Explanation Mode: {mode_label}\n\n"
        f"Submitted Code (preserve exact line numbers):\n"
        f"```{language.lower()}\n{code}\n```"
    )
    raw = _call_openai_json(
        api_key=api_key,
        base_url=getattr(config, "AI_BASE_URL", "https://api.openai.com/v1"),
        model=getattr(config, "AI_MODEL", "gpt-4o-mini"),
        timeout=getattr(config, "AI_TIMEOUT_SECONDS", 60),
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
    )
    return _normalize_analysis(raw, code=code, language=language, mode=mode, provider=getattr(config, "AI_MODEL", "openai"))


def generate_fix(code: str, language: str, config: Any) -> dict[str, Any]:
    """Generate suggested corrected code without silently overwriting the user's editor."""
    api_key = getattr(config, "AI_API_KEY", "")
    if not api_key:
        analysis = _static_analyze(code, language, "beginner")
        return {
            "analysis_provider": "static_local",
            "corrected_code": code,
            "has_changes": False,
            "summary": (
                "Automatic AI code rewriting requires AI_API_KEY in .env. "
                f"Static analysis found {len(analysis['errors'])} potential issue(s) to review."
            ),
            "modifications": [
                {
                    "line": err.get("line"),
                    "change": err.get("description", ""),
                    "reason": err.get("suggestion", ""),
                }
                for err in analysis["errors"]
            ],
        }

    user_prompt = (
        f"Programming Language: {language}\n\n"
        f"Original Code:\n```{language.lower()}\n{code}\n```\n\n"
        "Return corrected code only if errors or clear bugs exist."
    )
    raw = _call_openai_json(
        api_key=api_key,
        base_url=getattr(config, "AI_BASE_URL", "https://api.openai.com/v1"),
        model=getattr(config, "AI_MODEL", "gpt-4o-mini"),
        timeout=getattr(config, "AI_TIMEOUT_SECONDS", 60),
        system_prompt=FIX_SYSTEM_PROMPT,
        user_prompt=user_prompt,
    )
    return {
        "analysis_provider": getattr(config, "AI_MODEL", "openai"),
        "corrected_code": str(raw.get("corrected_code", code)),
        "has_changes": bool(raw.get("has_changes", False)),
        "summary": str(raw.get("summary", "Code review completed.")).strip(),
        "modifications": raw.get("modifications") if isinstance(raw.get("modifications"), list) else [],
    }
