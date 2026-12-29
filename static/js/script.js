/* ==========================================================================
   AI Code Explainer — Client-Side JavaScript
   Handles Theme Toggle, Sidebar Drawer, CodeMirror Editor, REST API calls,
   Tabbed Results Rendering, Copy/Download/Upload, Toasts & Confirm Modals.
   All user/AI text is safely escaped before DOM insertion.
   ========================================================================== */

(function () {
  "use strict";

  const CSRF_TOKEN = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

  // --------------------------------------------------------------------------
  // Safe HTML escaping helper (prevents XSS)
  // --------------------------------------------------------------------------
  function esc(value) {
    const str = value == null ? "" : String(value);
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  // --------------------------------------------------------------------------
  // Toast Notifications
  // --------------------------------------------------------------------------
  function showToast(message, type = "info") {
    let container = document.getElementById("toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "toast-container";
      container.className = "toast-container";
      document.body.appendChild(container);
    }
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.setAttribute("role", "status");
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transition = "opacity 200ms ease";
      setTimeout(() => toast.remove(), 220);
    }, 3200);
  }

  // --------------------------------------------------------------------------
  // Theme Toggle (Dark default, persisted in localStorage)
  // --------------------------------------------------------------------------
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("ace-theme", theme);
    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      btn.setAttribute("aria-label", theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
      btn.innerHTML =
        theme === "dark"
          ? `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>`
          : `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>`;
    });
  }

  const savedTheme = localStorage.getItem("ace-theme") || "dark";
  applyTheme(savedTheme);

  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
      applyTheme(next);
    });
  });

  // --------------------------------------------------------------------------
  // Mobile Navigation & Collapsible Sidebar
  // --------------------------------------------------------------------------
  const publicMenuBtn = document.getElementById("public-menu-btn");
  const publicNavLinks = document.getElementById("public-nav-links");
  if (publicMenuBtn && publicNavLinks) {
    publicMenuBtn.addEventListener("click", () => publicNavLinks.classList.toggle("open"));
  }

  const sidebar = document.getElementById("app-sidebar");
  const sidebarBackdrop = document.getElementById("sidebar-backdrop");
  const collapseBtn = document.getElementById("sidebar-collapse-btn");
  const mobileSidebarBtn = document.getElementById("mobile-sidebar-btn");

  if (collapseBtn && sidebar) {
    collapseBtn.addEventListener("click", () => sidebar.classList.toggle("collapsed"));
  }
  if (mobileSidebarBtn && sidebar && sidebarBackdrop) {
    mobileSidebarBtn.addEventListener("click", () => {
      sidebar.classList.add("mobile-open");
      sidebarBackdrop.classList.add("open");
    });
    sidebarBackdrop.addEventListener("click", () => {
      sidebar.classList.remove("mobile-open");
      sidebarBackdrop.classList.remove("open");
    });
  }

  // --------------------------------------------------------------------------
  // Reusable Delete Confirmation Modal (History Page)
  // --------------------------------------------------------------------------
  const confirmModal = document.getElementById("confirm-delete-modal");
  const confirmForm = document.getElementById("confirm-delete-form");
  const cancelDeleteBtn = document.getElementById("cancel-delete-btn");

  document.querySelectorAll("[data-delete-url]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (!confirmModal || !confirmForm) return;
      confirmForm.setAttribute("action", btn.getAttribute("data-delete-url"));
      confirmModal.classList.add("open");
    });
  });
  if (cancelDeleteBtn && confirmModal) {
    cancelDeleteBtn.addEventListener("click", () => confirmModal.classList.remove("open"));
    confirmModal.addEventListener("click", (e) => {
      if (e.target === confirmModal) confirmModal.classList.remove("open");
    });
  }

  // --------------------------------------------------------------------------
  // Helper: Copy & Download
  // --------------------------------------------------------------------------
  async function copyText(text, successMsg) {
    if (!text) {
      showToast("Nothing to copy yet.", "error");
      return;
    }
    try {
      await navigator.clipboard.writeText(text);
      showToast(successMsg, "success");
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      showToast(successMsg, "success");
    }
  }

  function downloadFile(filename, content, mime = "text/plain;charset=utf-8") {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function buildExplanationTxt(result, language) {
    const lines = [];
    lines.push(`AI CODE EXPLAINER — REPORT`);
    lines.push(`Language: ${result.detected_language || language}`);
    lines.push(`Mode: ${result.mode === "beginner" ? "Beginner Mode" : "Advanced Mode"}`);
    lines.push(`Provider: ${result.analysis_provider || "unknown"}`);
    lines.push("");
    lines.push("1. PROGRAM SUMMARY");
    lines.push(result.program_summary || "");
    lines.push("");
    if (result.purpose) {
      lines.push("Purpose: " + result.purpose);
      lines.push("");
    }
    if (result.beginner_explanation) {
      lines.push("2. WALKTHROUGH");
      lines.push(result.beginner_explanation);
      lines.push("");
    }
    lines.push("3. LINE-BY-LINE EXPLANATION");
    (result.line_by_line || []).forEach((item) => {
      lines.push(`Line ${item.line_number}: ${item.code}`);
      lines.push(`  -> [${item.purpose}] ${item.explanation}`);
    });
    lines.push("");
    lines.push("4. ERRORS & ISSUES");
    if (!(result.errors || []).length) {
      lines.push("No errors detected.");
    } else {
      result.errors.forEach((e) => {
        lines.push(`- [${e.certainty.toUpperCase()} / ${e.type}] Line ${e.line ?? "?"}: ${e.description}`);
        if (e.suggestion) lines.push(`  Fix: ${e.suggestion}`);
      });
    }
    lines.push("");
    lines.push("5. EXPECTED OUTPUT (PREDICTED, NOT EXECUTED)");
    const out = result.expected_output || {};
    if (out.available) lines.push(out.content || "");
    lines.push(`Assumptions: ${out.assumptions || "Not executed on server."}`);
    return lines.join("\n");
  }

  // --------------------------------------------------------------------------
  // Code Explainer Workspace Logic (runs only on /explain)
  // --------------------------------------------------------------------------
  const workspaceEl = document.getElementById("explainer-workspace");
  if (!workspaceEl) return;

  const sampleData = JSON.parse(document.getElementById("sample-code-data")?.textContent || "{}");
  const preloadDataEl = document.getElementById("preload-history-data");
  const preloadData = preloadDataEl ? JSON.parse(preloadDataEl.textContent || "null") : null;

  const langSelect = document.getElementById("language-select");
  const filenameLabel = document.getElementById("filename-label");
  const modeCheckbox = document.getElementById("beginner-mode-toggle");
  const modeBadge = document.getElementById("mode-status-badge");
  const countsLabel = document.getElementById("editor-counts");
  const textarea = document.getElementById("code-editor");

  const explainBtn = document.getElementById("explain-btn");
  const fixBtn = document.getElementById("fix-btn");
  const sampleBtn = document.getElementById("sample-btn");
  const copyCodeBtn = document.getElementById("copy-code-btn");
  const clearBtn = document.getElementById("clear-btn");
  const formatBtn = document.getElementById("format-btn");
  const uploadInput = document.getElementById("upload-file-input");

  const copyExpBtn = document.getElementById("copy-explanation-btn");
  const downloadTxtBtn = document.getElementById("download-txt-btn");
  const downloadFixBtn = document.getElementById("download-fix-btn");
  const saveHistoryBtn = document.getElementById("save-history-btn");

  const cmModes = {
    Python: "python",
    C: "text/x-csrc",
    "C++": "text/x-c++src",
    Java: "text/x-java",
    JavaScript: "javascript",
    HTML: "htmlmixed",
  };

  let editor = null;
  let lastResult = null;
  let lastFix = null;

  if (window.CodeMirror) {
    editor = CodeMirror.fromTextArea(textarea, {
      mode: cmModes[langSelect.value] || "python",
      lineNumbers: true,
      indentUnit: 4,
      tabSize: 4,
      indentWithTabs: false,
      matchBrackets: true,
      autoCloseBrackets: true,
      lineWrapping: false,
    });
    editor.on("change", updateCounts);
  } else {
    textarea.classList.add("editor-fallback");
    textarea.addEventListener("input", updateCounts);
  }

  function getCode() {
    return editor ? editor.getValue() : textarea.value;
  }

  function setCode(value) {
    if (editor) editor.setValue(value);
    else textarea.value = value;
    updateCounts();
  }

  function updateCounts() {
    const code = getCode();
    const lines = code ? code.split("\n").length : 0;
    const chars = code.length;
    countsLabel.textContent = `${lines} line${lines === 1 ? "" : "s"} · ${chars.toLocaleString()} chars`;
  }

  function updateModeBadge() {
    const beginner = modeCheckbox.checked;
    modeBadge.textContent = beginner ? "Beginner Mode On" : "Advanced Mode On";
    modeBadge.className = beginner ? "badge badge-cyan" : "badge badge-blue";
  }

  modeCheckbox.addEventListener("change", updateModeBadge);
  updateModeBadge();

  langSelect.addEventListener("change", () => {
    const lang = langSelect.value;
    if (editor) editor.setOption("mode", cmModes[lang] || "python");
    if (sampleData[lang]) filenameLabel.textContent = sampleData[lang].filename;
  });

  // Tab switching
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-tab");
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`tab-${target}`)?.classList.add("active");
    });
  });

  function switchTab(name) {
    document.querySelector(`.tab-btn[data-tab="${name}"]`)?.click();
  }

  // Toolbar Actions
  sampleBtn.addEventListener("click", () => {
    const lang = langSelect.value;
    const sample = sampleData[lang];
    if (sample) {
      setCode(sample.code);
      filenameLabel.textContent = sample.filename;
      showToast(`Loaded ${lang} sample code.`, "success");
    }
  });

  copyCodeBtn.addEventListener("click", () => copyText(getCode(), "Source code copied to clipboard."));

  clearBtn.addEventListener("click", () => {
    setCode("");
    filenameLabel.textContent = "untitled";
    showToast("Editor cleared.");
  });

  formatBtn.addEventListener("click", () => {
    const code = getCode();
    if (!code.trim()) return;
    // Safe client-side whitespace normalization (never alters logic)
    const cleaned = code
      .replace(/\t/g, "    ")
      .split("\n")
      .map((line) => line.replace(/[ \t]+$/, ""))
      .join("\n")
      .trimEnd() + "\n";
    setCode(cleaned);
    showToast("Normalized indentation and trailing spaces.", "success");
  });

  uploadInput.addEventListener("change", async () => {
    const file = uploadInput.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch("/api/upload", {
        method: "POST",
        headers: { "X-CSRFToken": CSRF_TOKEN },
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) {
        showToast(data.error || "Upload failed.", "error");
        return;
      }
      langSelect.value = data.language;
      if (editor) editor.setOption("mode", cmModes[data.language] || "python");
      filenameLabel.textContent = data.filename;
      setCode(data.code);
      showToast(`Loaded ${data.filename} (${data.language}).`, "success");
    } catch {
      showToast("Network error while uploading file.", "error");
    } finally {
      uploadInput.value = "";
    }
  });

  // Loading Skeleton
  function showLoadingSkeleton(label) {
    document.getElementById("tab-summary").innerHTML = `
      <div class="result-card">
        <div class="text-sm text-muted mb-3">${esc(label)}</div>
        <div class="skeleton" style="height:18px;width:60%;margin-bottom:10px;"></div>
        <div class="skeleton" style="height:14px;width:100%;margin-bottom:8px;"></div>
        <div class="skeleton" style="height:14px;width:85%;"></div>
      </div>
      <div class="result-two-col">
        <div class="result-card"><div class="skeleton" style="height:64px;width:100%;"></div></div>
        <div class="result-card"><div class="skeleton" style="height:64px;width:100%;"></div></div>
      </div>`;
    switchTab("summary");
  }

  // Render Structured Results
  function renderAnalysis(result) {
    lastResult = result;
    const errorCount = (result.errors || []).length;
    const errCountEl = document.getElementById("errors-count");
    if (errCountEl) errCountEl.textContent = String(errorCount);

    // 1. Summary Tab
    const symbolsHtml = (result.key_symbols || []).length
      ? result.key_symbols
          .map(
            (s) =>
              `<div class="symbol-item"><code>${esc(s.name)}</code> — ${esc(s.role)}</div>`
          )
          .join("")
      : `<div class="text-sm text-muted">No named functions or classes detected.</div>`;

    const conceptsHtml = (result.concepts || []).length
      ? result.concepts.map((c) => `<span class="badge badge-neutral">${esc(c)}</span>`).join("")
      : `<span class="text-sm text-muted">General syntax</span>`;

    const providerLabel =
      result.analysis_provider === "static_local"
        ? `<span class="badge badge-warning">Local Static Mode</span>`
        : `<span class="badge badge-primary">${esc(result.detected_language)} · AI</span>`;

    const limitationsHtml = (result.limitations || []).length
      ? `<div class="result-card" style="border-color:rgba(245,158,11,0.35);">
           <div class="result-card-header"><h3>Notes &amp; Limitations</h3><span class="badge badge-warning">Transparency</span></div>
           <ul style="margin:0;padding-left:18px;font-size:12.5px;color:var(--text-secondary);">
             ${result.limitations.map((l) => `<li>${esc(l)}</li>`).join("")}
           </ul>
         </div>`
      : "";

    document.getElementById("tab-summary").innerHTML = `
      <div class="result-card">
        <div class="result-card-header">
          <h3>What This Program Does</h3>
          ${providerLabel}
        </div>
        <p style="font-size:13.5px;color:var(--text-secondary);line-height:1.6;">${esc(result.program_summary)}</p>
        ${result.purpose ? `<p class="mt-2 text-sm text-muted"><strong style="color:var(--text-primary);">Purpose:</strong> ${esc(result.purpose)}</p>` : ""}
      </div>
      ${result.beginner_explanation ? `
        <div class="result-card">
          <div class="result-card-header">
            <h3>${result.mode === "beginner" ? "Beginner-Friendly Walkthrough" : "Technical Overview"}</h3>
            <span class="badge ${result.mode === "beginner" ? "badge-cyan" : "badge-blue"}">${result.mode === "beginner" ? "Simple English" : "Advanced"}</span>
          </div>
          <p style="font-size:13px;color:var(--text-secondary);line-height:1.6;">${esc(result.beginner_explanation)}</p>
        </div>` : ""}
      <div class="result-two-col mb-3">
        <div class="result-card" style="margin-bottom:0;">
          <div class="result-card-header"><h3>Key Functions &amp; Variables</h3></div>
          <div class="symbol-list">${symbolsHtml}</div>
        </div>
        <div class="result-card" style="margin-bottom:0;">
          <div class="result-card-header"><h3>Concepts Used</h3></div>
          <div class="concept-chips">${conceptsHtml}</div>
        </div>
      </div>
      ${limitationsHtml}`;

    // 2. Line-by-Line Tab
    const lblHtml = (result.line_by_line || [])
      .map(
        (item) => `
        <div class="lbl-row">
          <div class="lbl-num tabular-nums">${esc(item.line_number)}</div>
          <div style="min-width:0;">
            <code class="lbl-code">${esc(item.code === "" ? " " : item.code)}</code>
            <div class="lbl-exp">
              <span class="badge badge-neutral" style="margin-right:6px;">${esc(item.purpose || "Statement")}</span>
              ${esc(item.explanation)}
            </div>
          </div>
        </div>`
      )
      .join("");
    document.getElementById("tab-linebyline").innerHTML = lblHtml || `<div class="empty-state">No lines analyzed.</div>`;

    // 3. Errors Tab (Confirmed vs Possible)
    const confirmed = (result.errors || []).filter((e) => e.certainty === "confirmed");
    const possible = (result.errors || []).filter((e) => e.certainty !== "confirmed");
    const renderErrList = (list, label, cls) =>
      list
        .map(
          (e) => `
          <div class="result-card">
            <div class="result-card-header">
              <h3>${e.line ? `Line ${esc(e.line)}` : "General"} · ${esc(e.type)}</h3>
              <span class="badge ${cls}">${esc(label)}</span>
            </div>
            <p style="font-size:13px;color:var(--text-primary);margin-bottom:6px;">${esc(e.description)}</p>
            ${e.reason ? `<p class="text-sm text-muted" style="margin-bottom:6px;"><strong>Why:</strong> ${esc(e.reason)}</p>` : ""}
            ${e.suggestion ? `<p class="text-sm" style="color:var(--success-text);"><strong>Suggestion:</strong> ${esc(e.suggestion)}</p>` : ""}
          </div>`
        )
        .join("");

    document.getElementById("tab-errors").innerHTML = errorCount
      ? `${renderErrList(confirmed, "Confirmed Error", "badge-error")}${renderErrList(possible, "Possible Issue", "badge-warning")}`
      : `<div class="empty-state">
           <div class="empty-icon" style="background:var(--success-container);color:var(--success-text);">✓</div>
           <h3>No Errors Detected</h3>
           <p class="mt-2 text-sm">Static checks found no confirmed syntax issues or flagged risks. Always review edge cases before production.</p>
         </div>`;

    // 4. Optimize Tab
    const opts = result.optimizations || [];
    document.getElementById("tab-optimize").innerHTML = opts.length
      ? opts
          .map(
            (o) => `
            <div class="result-card">
              <div class="result-card-header"><h3>${esc(o.title)}</h3><span class="badge badge-blue">Improvement</span></div>
              <p class="text-sm text-muted" style="margin-bottom:6px;">${esc(o.reason)}</p>
              <p class="text-sm" style="color:var(--text-secondary);">${esc(o.suggestion)}</p>
            </div>`
          )
          .join("")
      : `<div class="empty-state"><p>No additional optimization suggestions for this snippet.</p></div>`;

    // 5. Output Tab
    const expOut = result.expected_output || {};
    document.getElementById("tab-output").innerHTML = `
      <div class="result-card">
        <div class="result-card-header">
          <h3>Expected Output</h3>
          <span class="badge ${expOut.available ? "badge-cyan" : "badge-warning"}">
            ${expOut.available ? "Predicted · Not Executed" : "Output Unavailable"}
          </span>
        </div>
        ${
          expOut.available
            ? `<div class="terminal-box">${esc(expOut.content || "(empty output)")}</div>`
            : `<p class="text-sm text-muted mt-2">Expected output could not be reliably determined from static analysis.</p>`
        }
        <p class="text-sm text-muted mt-3"><strong style="color:var(--text-primary);">Assumptions:</strong> ${esc(expOut.assumptions || "Code is never executed on the server.")}</p>
      </div>`;

    // 6. Corrected Code Tab (populate if AI provided one, never auto-overwrite editor)
    if (result.corrected_code) {
      renderFixPanel({
        corrected_code: result.corrected_code,
        has_changes: true,
        summary: "Suggested correction from analysis. Your original editor code was NOT modified.",
        modifications: result.modifications || [],
      });
    } else if (!lastFix) {
      document.getElementById("tab-fix").innerHTML = `
        <div class="empty-state">
          <p>Click <strong>Fix Code</strong> to generate a suggested corrected version without overwriting your original code.</p>
        </div>`;
    }

    // Enable export buttons
    copyExpBtn.disabled = false;
    downloadTxtBtn.disabled = false;
    if (saveHistoryBtn) saveHistoryBtn.disabled = false;
  }

  function renderFixPanel(fix) {
    lastFix = fix;
    const mods = (fix.modifications || [])
      .map(
        (m) => `
        <div class="result-card" style="padding:10px 12px;">
          <div class="text-sm"><strong style="color:var(--cyan-text);">Line ${esc(m.line ?? "?")}:</strong> ${esc(m.change)}</div>
          ${m.reason ? `<div class="text-sm text-muted mt-2">${esc(m.reason)}</div>` : ""}
        </div>`
      )
      .join("");

    document.getElementById("tab-fix").innerHTML = `
      <div class="result-card">
        <div class="result-card-header">
          <h3>Suggested Corrected Code</h3>
          <span class="badge ${fix.has_changes ? "badge-success" : "badge-neutral"}">${fix.has_changes ? "Changes Suggested" : "Original Kept"}</span>
        </div>
        <p class="text-sm text-muted mb-3">${esc(fix.summary)}</p>
        <pre class="code-pre">${esc(fix.corrected_code || getCode())}</pre>
        <div class="toolbar-group mt-3">
          <button type="button" class="btn btn-secondary btn-sm" id="copy-fix-inline-btn">Copy Corrected</button>
          <button type="button" class="btn btn-primary btn-sm" id="apply-fix-inline-btn">Apply to Editor</button>
        </div>
      </div>
      ${mods ? `<h4 style="font-size:13px;margin:14px 0 8px;color:var(--text-secondary);">What Changed</h4>${mods}` : ""}`;

    document.getElementById("copy-fix-inline-btn")?.addEventListener("click", () => {
      copyText(fix.corrected_code || "", "Corrected code copied.");
    });
    document.getElementById("apply-fix-inline-btn")?.addEventListener("click", () => {
      if (fix.corrected_code) {
        setCode(fix.corrected_code);
        showToast("Applied suggested code to editor.", "success");
      }
    });
    if (downloadFixBtn) downloadFixBtn.disabled = !fix.corrected_code;
  }

  // Explain My Code Action
  explainBtn.addEventListener("click", async () => {
    const code = getCode();
    if (!code.trim()) {
      showToast("Empty editor: paste source code or load a sample before analyzing.", "error");
      return;
    }
    explainBtn.disabled = true;
    explainBtn.textContent = "Analyzing...";
    showLoadingSkeleton("Analyzing code structure, errors, and line-by-line flow...");

    try {
      const res = await fetch("/api/explain", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": CSRF_TOKEN,
        },
        body: JSON.stringify({
          code,
          language: langSelect.value,
          mode: modeCheckbox.checked ? "beginner" : "advanced",
          save: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        showToast(data.error || "Analysis failed.", "error");
        document.getElementById("tab-summary").innerHTML = `<div class="empty-state"><p style="color:var(--error-text);">${esc(data.error || "Analysis failed.")}</p></div>`;
        return;
      }
      renderAnalysis(data.result);
      showToast(
        data.history_id
          ? "Analysis complete & saved to history!"
          : "Analysis complete!",
        "success"
      );
    } catch {
      showToast("Network error. Please retry.", "error");
    } finally {
      explainBtn.disabled = false;
      explainBtn.innerHTML = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2z"/></svg> Explain My Code`;
    }
  });

  // Fix Code Action
  fixBtn.addEventListener("click", async () => {
    const code = getCode();
    if (!code.trim()) {
      showToast("Paste source code before requesting a fix.", "error");
      return;
    }
    fixBtn.disabled = true;
    fixBtn.textContent = "Checking...";
    switchTab("fix");
    document.getElementById("tab-fix").innerHTML = `<div class="result-card"><div class="skeleton" style="height:120px;"></div></div>`;

    try {
      const res = await fetch("/api/fix", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": CSRF_TOKEN,
        },
        body: JSON.stringify({ code, language: langSelect.value }),
      });
      const data = await res.json();
      if (!res.ok) {
        showToast(data.error || "Could not generate fix.", "error");
        return;
      }
      renderFixPanel(data.fix);
      showToast("Fix review ready. Original editor code preserved.", "success");
    } catch {
      showToast("Network error while checking code.", "error");
    } finally {
      fixBtn.disabled = false;
      fixBtn.textContent = "Fix Code";
    }
  });

  // Export & Save Buttons
  copyExpBtn.addEventListener("click", () => {
    if (!lastResult) return;
    copyText(buildExplanationTxt(lastResult, langSelect.value), "Explanation copied to clipboard.");
  });

  downloadTxtBtn.addEventListener("click", () => {
    if (!lastResult) return;
    downloadFile("code_explanation.txt", buildExplanationTxt(lastResult, langSelect.value));
    showToast("Downloaded code_explanation.txt.", "success");
  });

  if (downloadFixBtn) {
    downloadFixBtn.addEventListener("click", () => {
      if (!lastFix?.corrected_code) return;
      const extMap = { Python: "py", C: "c", "C++": "cpp", Java: "java", JavaScript: "js", HTML: "html" };
      const ext = extMap[langSelect.value] || "txt";
      downloadFile(`corrected_code.${ext}`, lastFix.corrected_code);
      showToast(`Downloaded corrected_code.${ext}.`, "success");
    });
  }

  if (saveHistoryBtn) {
    saveHistoryBtn.addEventListener("click", async () => {
      if (!lastResult) return;
      try {
        const res = await fetch("/api/history", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": CSRF_TOKEN,
          },
          body: JSON.stringify({
            code: getCode(),
            language: langSelect.value,
            mode: modeCheckbox.checked ? "beginner" : "advanced",
            result: lastResult,
          }),
        });
        const data = await res.json();
        if (!res.ok) {
          showToast(data.error || "Please log in to save explanations.", "error");
          return;
        }
        showToast("Saved snapshot to your history.", "success");
      } catch {
        showToast("Could not save right now.", "error");
      }
    });
  }

  // Preload from History if ?history_id=... or load initial sample
  if (preloadData && preloadData.submitted_code) {
    langSelect.value = preloadData.programming_language;
    if (editor) editor.setOption("mode", cmModes[preloadData.programming_language] || "python");
    filenameLabel.textContent = `history_${preloadData.id}`;
    modeCheckbox.checked = preloadData.mode !== "advanced";
    updateModeBadge();
    setCode(preloadData.submitted_code);
    if (preloadData.result) renderAnalysis(preloadData.result);
  } else if (sampleData.Python) {
    setCode(sampleData.Python.code);
    filenameLabel.textContent = sampleData.Python.filename;
  } else {
    updateCounts();
  }
})();
