# AI Code Explainer

*Understand Code. Learn Smarter.*

A modern, responsive, full-stack educational web application built with **Flask**, **SQLAlchemy (MySQL & SQLite)**, **CodeMirror 5**, and **OpenAI-compatible AI APIs** — designed for beginner programmers and Computer Science Engineering students.

## Features

- **Code Editor**: Syntax highlighting (CodeMirror 5), line numbers, auto-indentation, live line/character counts, file upload with validation, copy code, clear editor, whitespace formatter, and sample code loader.
- **6 Supported Languages**: Python, C, C++, Java, JavaScript, and HTML.
- **Line-by-Line Explanation**: Preserves original line numbering (including blank lines) and explains keywords, variables, loops, and functions.
- **Error Detection & Suggestions**: Separates **Confirmed Errors** from **Possible Issues** (syntax, logical, runtime, and security flags) with clear suggested fixes. Never silently modifies your original code.
- **Expected Output**: Terminal-style output panel always labeled as *predicted, not executed*, along with stated assumptions.
- **Beginner & Advanced Modes**: Toggle between plain-English explanations with analogies and concise technical depth.
- **User Dashboard & History**: Secure registration/login, hashed passwords, explanation stats, language breakdown, searchable/filterable history, reopen in editor, TXT export, and confirmation-modal deletion.
- **Dark & Light Themes**: Dark-first developer dashboard matching the Stitch design system, with a persisted Light Mode toggle.
- **Honest Static Fallback**: Works immediately out-of-the-box without an API key using safe local static inspection (`ast` for Python + rule-based checks), clearly labeled until you configure `AI_API_KEY`.

## Folder Structure

```text
ai-code-explainer/
├── app.py                  # Flask app factory, models, page routes, REST API
├── config.py               # Environment-driven configuration (MySQL/SQLite/AI/Security)
├── requirements.txt        # Python dependencies
├── .env.example            # Safe environment variable template
├── database/
│   └── schema.sql          # MySQL schema (ai_code_explainer)
├── services/
│   └── ai_service.py       # OpenAI-compatible AI integration + safe static analyzer
├── templates/              # Jinja2 HTML templates (all 8 pages + error page)
├── static/
│   ├── css/style.css       # Dark/light design system CSS
│   └── js/script.js        # Editor, REST API client, tabs, toasts, modals
├── tests/
│   └── test_app.py         # Automated unit & integration tests
└── README.md
```

## Quick Start (Local Development)

```bash
cd ai-code-explainer
python3 -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Already created with a random SECRET_KEY
python app.py
```

Open **http://127.0.0.1:5000** in your browser.

By default (`USE_MYSQL=false`), the app automatically creates and uses a local SQLite database (`database/ai_code_explainer.db`) so it runs immediately with zero setup.

## Connecting to MySQL

1. Create the database and tables using the included schema:
   ```bash
   mysql -u root -p < database/schema.sql
   ```
2. Update your `.env` file:
   ```env
   USE_MYSQL=true
   MYSQL_HOST=localhost
   MYSQL_PORT=3306
   MYSQL_USER=root
   MYSQL_PASSWORD=your_mysql_password
   MYSQL_DATABASE=ai_code_explainer
   ```
   *(Or set a single `DATABASE_URL=mysql+pymysql://user:pass@host:3306/ai_code_explainer?charset=utf8mb4`.)*
3. Restart `python app.py`. SQLAlchemy connects via `PyMySQL` using parameterized queries.

## Configuring the AI API

Add your provider key to `.env` (never commit `.env` or expose keys in JavaScript):

```env
AI_API_KEY=sk-your-api-key-here
AI_BASE_URL=https://api.openai.com/v1
AI_MODEL=gpt-4o-mini
```

You can also use any **OpenAI-compatible** endpoint (such as OpenRouter, Groq, or Gemini's OpenAI compatibility endpoint) by changing `AI_BASE_URL` and `AI_MODEL`.

## REST API Endpoints

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Backend health & DB/AI status (never leaks keys) |
| `POST` | `/api/explain` | Analyze code (`code`, `language`, `mode`) and return structured JSON |
| `POST` | `/api/fix` | Suggest corrected code and modifications without overwriting editor |
| `POST` | `/api/upload` | Validate and read uploaded source code files |
| `GET` | `/api/history` | List authenticated user's saved explanations (`?q=`, `?language=`) |
| `POST` | `/api/history` | Save an explanation snapshot |
| `GET` | `/api/history/<id>` | Retrieve a single saved explanation |
| `DELETE` | `/api/history/<id>` | Delete a saved explanation |

## Running Automated Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## Security Highlights

- **Password hashing** via `werkzeug.security` (never plain text).
- **CSRF protection** on all HTML forms and `X-CSRFToken` headers on fetch requests.
- **No arbitrary code execution** on the Flask server — analysis is purely LLM/static.
- **Rate limiting** via `Flask-Limiter` on auth, contact, and AI endpoints.
- **SQL injection prevention** via SQLAlchemy ORM parameterized queries.
- **Output escaping** via Jinja2 autoescaping and client-side HTML escaping.
- **Secure session cookies** (`HttpOnly`, `SameSite=Lax`, optional `SESSION_COOKIE_SECURE=true` over HTTPS).

## Deployment Guide

1. Provision a Python 3.11+ host (e.g., Render, Railway, or an Ubuntu VPS) and a managed MySQL 8+ database.
2. Import `database/schema.sql` into your production MySQL database.
3. Set environment variables in your host's dashboard:
   - `FLASK_ENV=production`
   - `SECRET_KEY=<long-random-value>`
   - `SESSION_COOKIE_SECURE=true`
   - `DATABASE_URL=mysql+pymysql://...`
   - `AI_API_KEY=<your-key>`
   - `AI_BASE_URL=https://api.openai.com/v1`
   - `AI_MODEL=gpt-4o-mini`
4. Run with **Gunicorn**:
   ```bash
   gunicorn -w 2 -b 0.0.0.0:8000 "app:app"
   ```
5. Serve behind HTTPS (Nginx reverse proxy or platform TLS).
