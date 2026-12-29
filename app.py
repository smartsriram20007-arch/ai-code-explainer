import json
import re
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy import func
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from services.ai_service import AIServiceError, analyze_code, generate_fix

db = SQLAlchemy()
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address)

SAMPLE_CODE: dict[str, dict[str, str]] = {
    "Python": {
        "filename": "fibonacci_memo.py",
        "code": (
            "def fibonacci(n, memo={}):\n"
            "    if n in memo:\n"
            "        return memo[n]\n"
            "    if n <= 1:\n"
            "        return n\n"
            "    memo[n] = fibonacci(n - 1, memo) + fibonacci(n - 2, memo)\n"
            "    return memo[n]\n"
            "\n"
            "results = [fibonacci(i) for i in range(6)]\n"
            'print("Sequence:", results)\n'
        ),
    },
    "C": {
        "filename": "sum_array.c",
        "code": (
            "#include <stdio.h>\n"
            "\n"
            "int main(void) {\n"
            "    int numbers[] = {10, 20, 30, 40, 50};\n"
            "    int count = 5;\n"
            "    int total = 0;\n"
            "\n"
            "    for (int i = 0; i < count; i++) {\n"
            "        total += numbers[i];\n"
            "    }\n"
            "\n"
            '    printf("Total sum: %d\\n", total);\n'
            "    return 0;\n"
            "}\n"
        ),
    },
    "C++": {
        "filename": "palindrome.cpp",
        "code": (
            "#include <iostream>\n"
            "#include <string>\n"
            "\n"
            "bool isPalindrome(const std::string& word) {\n"
            "    int left = 0;\n"
            "    int right = static_cast<int>(word.size()) - 1;\n"
            "    while (left < right) {\n"
            "        if (word[left] != word[right]) return false;\n"
            "        left++;\n"
            "        right--;\n"
            "    }\n"
            "    return true;\n"
            "}\n"
            "\n"
            "int main() {\n"
            '    std::string input = "level";\n'
            '    std::cout << (isPalindrome(input) ? "Palindrome" : "Not a palindrome") << std::endl;\n'
            "    return 0;\n"
            "}\n"
        ),
    },
    "Java": {
        "filename": "GradeCalculator.java",
        "code": (
            "public class GradeCalculator {\n"
            "    public static String getGrade(int score) {\n"
            '        if (score >= 90) return "A";\n'
            '        if (score >= 80) return "B";\n'
            '        if (score >= 70) return "C";\n'
            '        return "Review Needed";\n'
            "    }\n"
            "\n"
            "    public static void main(String[] args) {\n"
            "        int studentScore = 84;\n"
            '        System.out.println("Score: " + studentScore);\n'
            '        System.out.println("Grade: " + getGrade(studentScore));\n'
            "    }\n"
            "}\n"
        ),
    },
    "JavaScript": {
        "filename": "debounce.js",
        "code": (
            "function filterEvenNumbers(values) {\n"
            "    return values.filter((num) => num % 2 === 0);\n"
            "}\n"
            "\n"
            "const sample = [3, 8, 12, 5, 20, 7];\n"
            "const evens = filterEvenNumbers(sample);\n"
            'console.log("Even numbers:", evens);\n'
            "const sum = evens.reduce((acc, n) => acc + n, 0);\n"
            'console.log("Sum:", sum);\n'
        ),
    },
    "HTML": {
        "filename": "student_card.html",
        "code": (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="UTF-8">\n'
            "  <title>Student Profile</title>\n"
            "</head>\n"
            "<body>\n"
            '  <section class="profile-card">\n'
            "    <h1>Aarav Kapoor</h1>\n"
            "    <p>Computer Science Engineering Student</p>\n"
            '    <button type="button">View Projects</button>\n'
            "  </section>\n"
            "</body>\n"
            "</html>\n"
        ),
    },
}


# =============================================================================
# Database Models (MySQL & SQLite compatible via SQLAlchemy)
# =============================================================================

class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    histories = db.relationship(
        "CodeHistory", backref="user", lazy="dynamic", cascade="all, delete-orphan"
    )

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def initials(self) -> str:
        parts = [p for p in re.split(r"[\s._-]+", self.username.strip()) if p]
        if len(parts) >= 2:
            return (parts[0][0] + parts[1][0]).upper()
        return self.username[:2].upper()


class CodeHistory(db.Model):
    __tablename__ = "code_history"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    programming_language = db.Column(db.String(30), nullable=False, index=True)
    mode = db.Column(db.String(20), nullable=False, default="beginner")
    submitted_code = db.Column(db.Text, nullable=False)
    program_summary = db.Column(db.String(500), nullable=False, default="")
    explanation = db.Column(db.Text, nullable=False, default="")
    error_analysis = db.Column(db.Text, nullable=False, default="")
    expected_output = db.Column(db.Text, nullable=False, default="")
    result_json = db.Column(db.Text, nullable=False, default="{}")
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True
    )

    def parsed_result(self) -> dict:
        try:
            data = json.loads(self.result_json)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}

    def to_dict(self, include_result: bool = False) -> dict:
        payload = {
            "id": self.id,
            "programming_language": self.programming_language,
            "mode": self.mode,
            "submitted_code": self.submitted_code,
            "program_summary": self.program_summary,
            "error_count": len(self.parsed_result().get("errors", [])),
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M UTC"),
        }
        if include_result:
            payload["result"] = self.parsed_result()
        return payload


class ContactMessage(db.Model):
    __tablename__ = "contact_messages"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    subject = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


# =============================================================================
# Helper Decorators & Utilities
# =============================================================================

def get_current_user() -> User | None:
    uid = session.get("user_id")
    if not uid:
        return None
    return db.session.get(User, uid)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if get_current_user() is None:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required."}), 401
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def is_valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email))


def _save_history_record(user: User, code: str, language: str, mode: str, result: dict) -> CodeHistory:
    summary = (result.get("program_summary") or "")[:495]
    explanation_text = result.get("beginner_explanation") or summary
    errors = result.get("errors") or []
    error_text = (
        "; ".join(f"Line {e.get('line', '?')}: {e.get('description', '')}" for e in errors)
        if errors
        else "No errors detected."
    )
    exp_out = result.get("expected_output") or {}
    output_text = exp_out.get("content") if exp_out.get("available") else exp_out.get("assumptions", "")

    record = CodeHistory(
        user_id=user.id,
        programming_language=language,
        mode=mode,
        submitted_code=code,
        program_summary=summary,
        explanation=explanation_text,
        error_analysis=error_text,
        expected_output=output_text or "",
        result_json=json.dumps(result),
    )
    db.session.add(record)
    db.session.commit()
    return record


# =============================================================================
# Application Factory
# =============================================================================

def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    with app.app_context():
        db.create_all()

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.context_processor
    def inject_globals():
        return {
            "current_user": get_current_user(),
            "supported_languages": app.config["SUPPORTED_LANGUAGES"],
            "ai_configured": bool(app.config.get("AI_API_KEY")),
            "ai_model": app.config.get("AI_MODEL", "gpt-4o-mini"),
            "current_year": datetime.now(timezone.utc).year,
        }

    # -------------------------------------------------------------------------
    # Page Routes
    # -------------------------------------------------------------------------

    @app.route("/")
    def index():
        return render_template("index.html", active_page="home")

    @app.route("/explain")
    def explain():
        history_id = request.args.get("history_id", type=int)
        preload = None
        if history_id:
            user = get_current_user()
            if user:
                record = CodeHistory.query.filter_by(id=history_id, user_id=user.id).first()
                if record:
                    preload = record.to_dict(include_result=True)
        return render_template(
            "explain.html",
            active_page="explain",
            sample_code=SAMPLE_CODE,
            preload=preload,
            max_code_length=app.config["MAX_CODE_LENGTH"],
        )

    @app.route("/register", methods=["GET", "POST"])
    @limiter.limit("15 per hour", methods=["POST"])
    def register():
        if get_current_user():
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            email = (request.form.get("email") or "").strip().lower()
            password = request.form.get("password") or ""
            confirm = request.form.get("confirm_password") or ""

            if len(username) < 3 or len(username) > 50 or not re.match(r"^[a-zA-Z0-9_.\- ]+$", username):
                flash("Username must be 3–50 characters (letters, numbers, spaces, _, -, .).", "error")
                return render_template("register.html", username=username, email=email), 400
            if not is_valid_email(email):
                flash("Please enter a valid email address.", "error")
                return render_template("register.html", username=username, email=email), 400
            if len(password) < 8:
                flash("Password must be at least 8 characters long.", "error")
                return render_template("register.html", username=username, email=email), 400
            if password != confirm:
                flash("Passwords do not match.", "error")
                return render_template("register.html", username=username, email=email), 400

            if User.query.filter(func.lower(User.email) == email).first():
                flash("An account with this email already exists.", "error")
                return render_template("register.html", username=username, email=email), 409
            if User.query.filter(func.lower(User.username) == username.lower()).first():
                flash("This username is already taken. Please pick another.", "error")
                return render_template("register.html", username=username, email=email), 409

            user = User(username=username, email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()

            session.clear()
            session["user_id"] = user.id
            flash(f"Welcome, {user.username}! Your account has been created.", "success")
            return redirect(url_for("dashboard"))

        return render_template("register.html", active_page="register")

    @app.route("/login", methods=["GET", "POST"])
    @limiter.limit("20 per hour", methods=["POST"])
    def login():
        if get_current_user():
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            identifier = (request.form.get("email") or "").strip().lower()
            password = request.form.get("password") or ""
            next_url = request.args.get("next", "")

            if not identifier or not password:
                flash("Please enter both your email/username and password.", "error")
                return render_template("login.html", email=identifier), 400

            user = User.query.filter(
                (func.lower(User.email) == identifier) | (func.lower(User.username) == identifier)
            ).first()
            if not user or not user.check_password(password):
                flash("Invalid credentials. Please check your email and password.", "error")
                return render_template("login.html", email=identifier), 401

            session.clear()
            session["user_id"] = user.id
            flash(f"Welcome back, {user.username}!", "success")

            if next_url and next_url.startswith("/") and not next_url.startswith("//") and not next_url.startswith("/\\"):
                return redirect(next_url)
            return redirect(url_for("dashboard"))

        return render_template("login.html", active_page="login")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        flash("You have been logged out safely.", "success")
        return redirect(url_for("index"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        user = get_current_user()
        total_explanations = CodeHistory.query.filter_by(user_id=user.id).count()
        recent_items = (
            CodeHistory.query.filter_by(user_id=user.id)
            .order_by(CodeHistory.created_at.desc())
            .limit(6)
            .all()
        )
        lang_rows = (
            db.session.query(CodeHistory.programming_language, func.count(CodeHistory.id))
            .filter_by(user_id=user.id)
            .group_by(CodeHistory.programming_language)
            .all()
        )
        lang_counts = {lang: count for lang, count in lang_rows}
        language_stats = [
            {
                "name": lang,
                "count": lang_counts.get(lang, 0),
                "percent": round((lang_counts.get(lang, 0) / total_explanations) * 100)
                if total_explanations
                else 0,
            }
            for lang in app.config["SUPPORTED_LANGUAGES"]
        ]
        top_language = max(language_stats, key=lambda item: item["count"])["name"] if total_explanations else "None yet"

        return render_template(
            "dashboard.html",
            active_page="dashboard",
            total_explanations=total_explanations,
            recent_items=recent_items,
            language_stats=language_stats,
            top_language=top_language,
        )

    @app.route("/history")
    @login_required
    def history():
        user = get_current_user()
        query_text = (request.args.get("q") or "").strip()
        lang_filter = (request.args.get("language") or "").strip()

        q = CodeHistory.query.filter_by(user_id=user.id)
        if lang_filter and lang_filter in app.config["SUPPORTED_LANGUAGES"]:
            q = q.filter_by(programming_language=lang_filter)
        if query_text:
            like = f"%{query_text}%"
            q = q.filter(
                (CodeHistory.submitted_code.ilike(like))
                | (CodeHistory.program_summary.ilike(like))
                | (CodeHistory.programming_language.ilike(like))
            )
        items = q.order_by(CodeHistory.created_at.desc()).all()
        return render_template(
            "history.html",
            active_page="history",
            items=items,
            query_text=query_text,
            lang_filter=lang_filter,
        )

    @app.route("/history/<int:history_id>")
    @login_required
    def history_detail(history_id: int):
        user = get_current_user()
        record = CodeHistory.query.filter_by(id=history_id, user_id=user.id).first_or_404()
        return render_template(
            "history_detail.html",
            active_page="history",
            record=record,
            result=record.parsed_result(),
        )

    @app.route("/delete-history/<int:history_id>", methods=["POST"])
    @login_required
    def delete_history(history_id: int):
        user = get_current_user()
        record = CodeHistory.query.filter_by(id=history_id, user_id=user.id).first_or_404()
        db.session.delete(record)
        db.session.commit()
        flash("Explanation deleted from your history.", "success")
        return redirect(url_for("history"))

    @app.route("/about")
    def about():
        return render_template("about.html", active_page="about")

    @app.route("/contact", methods=["GET", "POST"])
    @limiter.limit("10 per hour", methods=["POST"])
    def contact():
        if request.method == "POST":
            name = (request.form.get("name") or "").strip()
            email = (request.form.get("email") or "").strip().lower()
            subject = (request.form.get("subject") or "").strip()
            message = (request.form.get("message") or "").strip()

            if not name or not is_valid_email(email) or not subject or len(message) < 10:
                flash("Please fill in all fields with a valid email and message (10+ characters).", "error")
                return render_template(
                    "contact.html",
                    active_page="contact",
                    form_data={"name": name, "email": email, "subject": subject, "message": message},
                ), 400

            db.session.add(
                ContactMessage(
                    name=name[:100],
                    email=email[:120],
                    subject=subject[:150],
                    message=message[:4000],
                )
            )
            db.session.commit()
            flash("Thank you! Your message has been recorded.", "success")
            return redirect(url_for("contact"))

        return render_template("contact.html", active_page="contact", form_data={})

    # -------------------------------------------------------------------------
    # REST API Endpoints
    # -------------------------------------------------------------------------

    @app.route("/api/health", methods=["GET"])
    def api_health():
        db_backend = app.config["SQLALCHEMY_DATABASE_URI"].split("://", 1)[0].split("+", 1)[0]
        return jsonify(
            {
                "status": "ok",
                "database": db_backend,
                "ai_configured": bool(app.config.get("AI_API_KEY")),
                "ai_model": app.config.get("AI_MODEL") if app.config.get("AI_API_KEY") else "static_local",
                "supported_languages": app.config["SUPPORTED_LANGUAGES"],
            }
        )

    @app.route("/api/explain", methods=["POST"])
    @limiter.limit(lambda: app.config.get("RATELIMIT_AI", "20 per minute"))
    def api_explain():
        payload = request.get_json(silent=True) or {}
        code = payload.get("code")
        language = (payload.get("language") or "").strip()
        mode = (payload.get("mode") or "beginner").strip().lower()
        auto_save = bool(payload.get("save", True))

        if not isinstance(code, str) or not code.strip():
            return jsonify({"error": "Empty editor: paste source code or load a sample before analyzing."}), 400
        if len(code) > app.config["MAX_CODE_LENGTH"]:
            return jsonify(
                {"error": f"Code exceeds maximum length of {app.config['MAX_CODE_LENGTH']:,} characters."}
            ), 413
        if language not in app.config["SUPPORTED_LANGUAGES"]:
            return jsonify(
                {"error": f"Unsupported language. Choose one of: {', '.join(app.config['SUPPORTED_LANGUAGES'])}."}
            ), 400
        if mode not in ("beginner", "advanced"):
            mode = "beginner"

        try:
            result = analyze_code(code=code, language=language, mode=mode, config=app.config)
        except AIServiceError as exc:
            return jsonify({"error": exc.message}), exc.status_code

        saved_id = None
        user = get_current_user()
        if user and auto_save:
            record = _save_history_record(user, code, language, mode, result)
            saved_id = record.id

        return jsonify({"result": result, "history_id": saved_id})

    @app.route("/api/fix", methods=["POST"])
    @limiter.limit(lambda: app.config.get("RATELIMIT_AI", "20 per minute"))
    def api_fix():
        payload = request.get_json(silent=True) or {}
        code = payload.get("code")
        language = (payload.get("language") or "").strip()

        if not isinstance(code, str) or not code.strip():
            return jsonify({"error": "Paste source code before requesting a fix."}), 400
        if len(code) > app.config["MAX_CODE_LENGTH"]:
            return jsonify(
                {"error": f"Code exceeds maximum length of {app.config['MAX_CODE_LENGTH']:,} characters."}
            ), 413
        if language not in app.config["SUPPORTED_LANGUAGES"]:
            return jsonify({"error": "Unsupported programming language."}), 400

        try:
            fix_result = generate_fix(code=code, language=language, config=app.config)
        except AIServiceError as exc:
            return jsonify({"error": exc.message}), exc.status_code

        return jsonify({"fix": fix_result})

    @app.route("/api/upload", methods=["POST"])
    def api_upload():
        file = request.files.get("file")
        if not file or not file.filename:
            return jsonify({"error": "No file selected."}), 400

        ext = Path(file.filename).suffix.lower()
        allowed = app.config["ALLOWED_UPLOAD_EXTENSIONS"]
        if ext not in allowed:
            return jsonify(
                {"error": f"Invalid file type '{ext}'. Allowed: {', '.join(sorted(allowed.keys()))}."}
            ), 400

        raw_bytes = file.read(app.config["MAX_CODE_LENGTH"] + 1)
        if len(raw_bytes) > app.config["MAX_CODE_LENGTH"]:
            return jsonify(
                {"error": f"File is too large. Maximum size is {app.config['MAX_CODE_LENGTH']:,} characters."}
            ), 413
        try:
            content = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return jsonify({"error": "Uploaded file must be UTF-8 plain text source code."}), 400

        return jsonify(
            {
                "filename": Path(file.filename).name,
                "language": allowed[ext],
                "code": content,
            }
        )

    @app.route("/api/history", methods=["GET"])
    @login_required
    def api_history_list():
        user = get_current_user()
        q_text = (request.args.get("q") or "").strip()
        lang = (request.args.get("language") or "").strip()

        query = CodeHistory.query.filter_by(user_id=user.id)
        if lang and lang in app.config["SUPPORTED_LANGUAGES"]:
            query = query.filter_by(programming_language=lang)
        if q_text:
            like = f"%{q_text}%"
            query = query.filter(
                (CodeHistory.submitted_code.ilike(like))
                | (CodeHistory.program_summary.ilike(like))
            )
        records = query.order_by(CodeHistory.created_at.desc()).limit(100).all()
        return jsonify({"items": [r.to_dict(include_result=False) for r in records]})

    @app.route("/api/history", methods=["POST"])
    @login_required
    def api_history_save():
        user = get_current_user()
        payload = request.get_json(silent=True) or {}
        code = payload.get("code")
        language = (payload.get("language") or "").strip()
        mode = (payload.get("mode") or "beginner").strip().lower()
        result = payload.get("result")

        if not isinstance(code, str) or not code.strip():
            return jsonify({"error": "Code is required to save."}), 400
        if len(code) > app.config["MAX_CODE_LENGTH"]:
            return jsonify(
                {"error": f"Code exceeds maximum length of {app.config['MAX_CODE_LENGTH']:,} characters."}
            ), 413
        if language not in app.config["SUPPORTED_LANGUAGES"]:
            return jsonify({"error": "Invalid language."}), 400
        if mode not in ("beginner", "advanced"):
            mode = "beginner"
        if not isinstance(result, dict):
            return jsonify({"error": "Analysis result JSON is required."}), 400

        record = _save_history_record(user, code, language, mode, result)
        return jsonify({"id": record.id, "message": "Saved to your explanation history."}), 201

    @app.route("/api/history/<int:history_id>", methods=["GET"])
    @login_required
    def api_history_get(history_id: int):
        user = get_current_user()
        record = CodeHistory.query.filter_by(id=history_id, user_id=user.id).first()
        if not record:
            return jsonify({"error": "History record not found."}), 404
        return jsonify({"item": record.to_dict(include_result=True)})

    @app.route("/api/history/<int:history_id>", methods=["DELETE"])
    @login_required
    def api_history_delete(history_id: int):
        user = get_current_user()
        record = CodeHistory.query.filter_by(id=history_id, user_id=user.id).first()
        if not record:
            return jsonify({"error": "History record not found."}), 404
        db.session.delete(record)
        db.session.commit()
        return jsonify({"message": "History record deleted."})

    # -------------------------------------------------------------------------
    # Safe Error Handlers (Never expose stack traces)
    # -------------------------------------------------------------------------

    def _error_response(code: int, title: str, message: str):
        if request.path.startswith("/api/"):
            return jsonify({"error": message}), code
        return render_template("error.html", code=code, title=title, message=message), code

    @app.errorhandler(CSRFError)
    def handle_csrf_error(exc):
        return _error_response(400, "Session Security Check Failed", "Your CSRF token expired or was missing. Please refresh the page and try again.")

    @app.errorhandler(400)
    def handle_400(exc):
        return _error_response(400, "Bad Request", "The request could not be understood. Please check your input.")

    @app.errorhandler(403)
    def handle_403(exc):
        return _error_response(403, "Access Denied", "You do not have permission to view this resource.")

    @app.errorhandler(404)
    def handle_404(exc):
        return _error_response(404, "Page Not Found", "We couldn't find the page you were looking for.")

    @app.errorhandler(413)
    def handle_413(exc):
        return _error_response(413, "Payload Too Large", "The submitted code or file exceeds the maximum allowed size.")

    @app.errorhandler(429)
    def handle_429(exc):
        return _error_response(429, "Too Many Requests", "You've reached the rate limit. Please wait a moment and try again.")

    @app.errorhandler(500)
    def handle_500(exc):
        db.session.rollback()
        return _error_response(500, "Unexpected Server Error", "Something went wrong on our side. Please try again shortly.")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
