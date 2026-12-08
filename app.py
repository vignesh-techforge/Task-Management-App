"""
Task Management Application
===========================
A full-stack web app built with Flask (backend), SQLite (database) and
plain HTML/CSS/JavaScript (frontend).

Users can register, log in, and manage their own tasks (create, read,
update, delete). Every task belongs to exactly one user, and every query
that touches tasks is filtered by the logged-in user's id.

File layout of this module (read it top to bottom):
    1. Configuration
    2. Database helpers
    3. Authentication helpers
    4. Validation helpers
    5. Routes: authentication (register, login, logout)
    6. Routes: tasks (dashboard, add, edit, status, delete)
    7. Error handlers and security headers
"""

import os
import re
import secrets
import sqlite3
from datetime import date, datetime
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash


# ---------------------------------------------------------------------------
# 1. Configuration
# ---------------------------------------------------------------------------

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# Path of the SQLite file. It is created automatically on first run.
# DATABASE_PATH can override it (the automated tests use this).
DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "database.db"))

# Allowed values for task status and priority. The database also enforces
# them with CHECK constraints, so invalid values can never be stored.
STATUSES = ("Pending", "In Progress", "Completed")
PRIORITIES = ("Low", "Medium", "High")

# Input limits used by the validation functions.
TITLE_MAX = 100
DESCRIPTION_MAX = 1000
SEARCH_MAX = 100
PASSWORD_MIN = 8
PASSWORD_MAX = 128

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,30}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def load_secret_key():
    """
    Return the key Flask uses to sign session cookies and CSRF tokens.

    Order of preference:
      1. The SECRET_KEY environment variable (best for deployment).
      2. A random key saved in 'secret.key' next to this file, so that
         logins survive a server restart during local development.
      3. If neither exists, a new random key is generated and saved.
    """
    env_key = os.environ.get("SECRET_KEY")
    if env_key:
        return env_key

    key_path = os.path.join(BASE_DIR, "secret.key")
    if os.path.exists(key_path):
        with open(key_path, "r", encoding="utf-8") as key_file:
            saved_key = key_file.read().strip()
        if saved_key:
            return saved_key

    new_key = secrets.token_hex(32)
    with open(key_path, "w", encoding="utf-8") as key_file:
        key_file.write(new_key)
    return new_key


app = Flask(__name__)
app.config["SECRET_KEY"] = load_secret_key()
app.config["SESSION_COOKIE_HTTPONLY"] = True      # JavaScript cannot read the cookie
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"     # extra protection against CSRF
app.config["WTF_CSRF_TIME_LIMIT"] = None          # CSRF token lasts as long as the session
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024      # reject request bodies over 64 KB

# CSRFProtect checks a hidden "csrf_token" field on every POST request.
csrf = CSRFProtect(app)


# ---------------------------------------------------------------------------
# 2. Database helpers
# ---------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'Pending'
                CHECK (status IN ('Pending', 'In Progress', 'Completed')),
    priority    TEXT NOT NULL DEFAULT 'Medium'
                CHECK (priority IN ('Low', 'Medium', 'High')),
    due_date    TEXT,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_tasks_user_id ON tasks (user_id);
"""


def init_db():
    """Create the tables if they do not exist yet (safe to run every start)."""
    connection = sqlite3.connect(DATABASE)
    connection.executescript(SCHEMA)
    connection.commit()
    connection.close()


def get_db():
    """
    Return the database connection for the current request.

    The connection is stored on Flask's `g` object, so each request opens
    one connection and reuses it. SQLite only enforces foreign keys when
    PRAGMA foreign_keys is switched on for the connection.
    """
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row  # lets us use row["column_name"]
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(error=None):
    """Close the connection when the request ends (even if an error happened)."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


init_db()


# ---------------------------------------------------------------------------
# 3. Authentication helpers
# ---------------------------------------------------------------------------

@app.before_request
def load_logged_in_user():
    """
    Runs before every request. If the session holds a user id, load that
    user from the database into g.user. Otherwise g.user is None.
    This means a deleted or invalid user id in a cookie never counts as logged in.
    """
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        g.user = get_db().execute(
            "SELECT id, username, email FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if g.user is None:
            session.clear()


def login_required(view):
    """Decorator: send anonymous visitors to the login page."""

    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped_view


@app.context_processor
def inject_template_constants():
    """Make these values available in every template."""
    return {"STATUSES": STATUSES, "PRIORITIES": PRIORITIES}


# ---------------------------------------------------------------------------
# 4. Validation helpers
# ---------------------------------------------------------------------------

def validate_registration(username, email, password, confirm_password):
    """Return a list of error messages (an empty list means the input is valid)."""
    errors = []

    if not USERNAME_PATTERN.match(username):
        errors.append("Username must be 3-30 characters: letters, numbers and underscores only.")

    if len(email) > 254 or not EMAIL_PATTERN.match(email):
        errors.append("Please enter a valid email address.")

    if len(password) < PASSWORD_MIN:
        errors.append(f"Password must be at least {PASSWORD_MIN} characters long.")
    elif len(password) > PASSWORD_MAX:
        errors.append(f"Password must be at most {PASSWORD_MAX} characters long.")

    if password != confirm_password:
        errors.append("Password and confirmation do not match.")

    return errors


def read_task_form(include_status):
    """
    Read and validate the task form (used by both 'add' and 'edit').

    Returns (form, errors):
      form   - a dict of cleaned values, also used to refill the form on error
      errors - a list of error messages (empty if everything is valid)
    """
    form = {
        "title": request.form.get("title", "").strip(),
        "description": request.form.get("description", "").strip(),
        "priority": request.form.get("priority", ""),
        "status": request.form.get("status", "Pending") if include_status else "Pending",
        "due_date": request.form.get("due_date", "").strip(),
    }
    errors = []

    if not form["title"]:
        errors.append("Task title is required.")
    elif len(form["title"]) > TITLE_MAX:
        errors.append(f"Task title must be at most {TITLE_MAX} characters.")

    if len(form["description"]) > DESCRIPTION_MAX:
        errors.append(f"Description must be at most {DESCRIPTION_MAX} characters.")

    if form["priority"] not in PRIORITIES:
        errors.append("Please choose a priority: Low, Medium or High.")

    if form["status"] not in STATUSES:
        errors.append("Please choose a valid status.")

    # The due date is optional. If given, it must be a real calendar date.
    # We re-format it as YYYY-MM-DD so dates always sort and compare correctly.
    if form["due_date"]:
        try:
            parsed = datetime.strptime(form["due_date"], "%Y-%m-%d")
            form["due_date"] = parsed.date().isoformat()
        except ValueError:
            errors.append("Due date must be a valid date.")

    return form, errors


def escape_like(text):
    """Escape the special characters of SQL LIKE so '%' and '_' search literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def redirect_to_dashboard():
    """
    Redirect back to the dashboard, keeping the user's search/filters.

    The dashboard sends its own URL in a hidden "next" field. We only accept
    values that point to our own dashboard, so this cannot be abused as an
    "open redirect" to another website.
    """
    next_url = request.form.get("next", "")
    if next_url == "/dashboard" or next_url.startswith("/dashboard?"):
        if "\\" not in next_url and "\n" not in next_url and "\r" not in next_url:
            return redirect(next_url)
    return redirect(url_for("dashboard"))


# ---------------------------------------------------------------------------
# 5. Routes: authentication
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    """Home page: go to the dashboard if logged in, otherwise to the login page."""
    if g.user:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    """Show the registration form (GET) or create a new account (POST)."""
    if g.user:
        return redirect(url_for("dashboard"))

    form = {"username": "", "email": ""}

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        errors = validate_registration(username, email, password, confirm_password)

        if not errors:
            db = get_db()
            try:
                # The password is never stored: only a salted hash of it.
                db.execute(
                    "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                    (username, email, generate_password_hash(password, method="pbkdf2:sha256")),
                )
                db.commit()
            except sqlite3.IntegrityError:
                # UNIQUE constraint on username or email was violated.
                errors.append("That username or email is already registered.")
            else:
                flash("Account created. You can log in now.", "success")
                return redirect(url_for("login"))

        for message in errors:
            flash(message, "error")
        form = {"username": username, "email": email}

    return render_template("register.html", form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    """Show the login form (GET) or check the credentials (POST)."""
    if g.user:
        return redirect(url_for("dashboard"))

    identifier = ""

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")

        user = get_db().execute(
            "SELECT id, password_hash FROM users WHERE username = ? OR email = ?",
            (identifier, identifier),
        ).fetchone()

        if user is not None and check_password_hash(user["password_hash"], password):
            # Clear the old session first (prevents session fixation),
            # then remember who is logged in.
            session.clear()
            session["user_id"] = user["id"]
            flash("Welcome back!", "success")
            return redirect(url_for("dashboard"))

        # Same message for "unknown user" and "wrong password" on purpose.
        flash("Invalid username/email or password.", "error")

    return render_template("login.html", identifier=identifier)


@app.route("/logout", methods=["POST"])
def logout():
    """Log out. This is a POST request so that other sites cannot log users out."""
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# 6. Routes: tasks
# ---------------------------------------------------------------------------

def get_task_or_404(task_id):
    """
    Fetch one task that belongs to the logged-in user.

    The query filters by BOTH the task id and the user id. If someone changes
    the id in the URL to another user's task, no row is found and we answer
    404 - the same answer as for a task that does not exist at all.
    """
    task = get_db().execute(
        "SELECT * FROM tasks WHERE id = ? AND user_id = ?",
        (task_id, g.user["id"]),
    ).fetchone()
    if task is None:
        abort(404)
    return task


@app.route("/dashboard")
@login_required
def dashboard():
    """Show statistics and the task list, with optional search and filters."""
    db = get_db()
    user_id = g.user["id"]

    # Read filters from the URL (?q=...&status=...&priority=...).
    # Unknown status/priority values are ignored instead of causing errors.
    search = request.args.get("q", "").strip()[:SEARCH_MAX]
    status = request.args.get("status", "")
    priority = request.args.get("priority", "")
    if status not in STATUSES:
        status = ""
    if priority not in PRIORITIES:
        priority = ""

    # Build the task query. The SQL text only contains fixed fragments and
    # "?" placeholders; user input is passed separately as parameters,
    # which is what prevents SQL injection.
    sql = "SELECT * FROM tasks WHERE user_id = ?"
    params = [user_id]

    if search:
        pattern = "%" + escape_like(search) + "%"
        sql += " AND (title LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')"
        params.extend([pattern, pattern])
    if status:
        sql += " AND status = ?"
        params.append(status)
    if priority:
        sql += " AND priority = ?"
        params.append(priority)

    # Tasks with the earliest due date first; tasks without a date last.
    sql += " ORDER BY (due_date IS NULL), due_date ASC, id DESC"
    tasks = db.execute(sql, params).fetchall()

    # Statistics are always counted from ALL of the user's tasks in the
    # database (they do not change when a filter is applied).
    rows = db.execute(
        "SELECT status, COUNT(*) AS total FROM tasks WHERE user_id = ? GROUP BY status",
        (user_id,),
    ).fetchall()
    counts = {row["status"]: row["total"] for row in rows}
    stats = {
        "total": sum(counts.values()),
        "pending": counts.get("Pending", 0),
        "in_progress": counts.get("In Progress", 0),
        "completed": counts.get("Completed", 0),
    }

    return render_template(
        "dashboard.html",
        tasks=tasks,
        stats=stats,
        search=search,
        selected_status=status,
        selected_priority=priority,
        filters_active=bool(search or status or priority),
        today=date.today().isoformat(),
    )


@app.route("/tasks/add", methods=["GET", "POST"])
@login_required
def add_task():
    """Show the 'new task' form (GET) or save the new task (POST)."""
    form = {"title": "", "description": "", "priority": "Medium", "status": "Pending", "due_date": ""}

    if request.method == "POST":
        form, errors = read_task_form(include_status=False)

        if not errors:
            db = get_db()
            db.execute(
                "INSERT INTO tasks (user_id, title, description, status, priority, due_date) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    g.user["id"],
                    form["title"],
                    form["description"],
                    form["status"],
                    form["priority"],
                    form["due_date"] or None,
                ),
            )
            db.commit()
            flash("Task added.", "success")
            return redirect(url_for("dashboard"))

        for message in errors:
            flash(message, "error")

    return render_template(
        "add_task.html",
        form=form,
        form_action=url_for("add_task"),
        submit_label="Add task",
        show_status=False,
    )


@app.route("/tasks/<int:task_id>/edit", methods=["GET", "POST"])
@login_required
def edit_task(task_id):
    """Show the edit form (GET) or save the changes (POST)."""
    task = get_task_or_404(task_id)

    form = {
        "title": task["title"],
        "description": task["description"],
        "priority": task["priority"],
        "status": task["status"],
        "due_date": task["due_date"] or "",
    }

    if request.method == "POST":
        form, errors = read_task_form(include_status=True)

        if not errors:
            db = get_db()
            db.execute(
                "UPDATE tasks SET title = ?, description = ?, status = ?, priority = ?, due_date = ? "
                "WHERE id = ? AND user_id = ?",
                (
                    form["title"],
                    form["description"],
                    form["status"],
                    form["priority"],
                    form["due_date"] or None,
                    task_id,
                    g.user["id"],
                ),
            )
            db.commit()
            flash("Task updated.", "success")
            return redirect(url_for("dashboard"))

        for message in errors:
            flash(message, "error")

    return render_template(
        "edit_task.html",
        form=form,
        form_action=url_for("edit_task", task_id=task_id),
        submit_label="Save changes",
        show_status=True,
    )


@app.route("/tasks/<int:task_id>/status", methods=["POST"])
@login_required
def update_status(task_id):
    """Quick status change from the dashboard (the drop-down on each task)."""
    task = get_task_or_404(task_id)
    new_status = request.form.get("status", "")

    if new_status not in STATUSES:
        flash("Please choose a valid status.", "error")
    else:
        db = get_db()
        db.execute(
            "UPDATE tasks SET status = ? WHERE id = ? AND user_id = ?",
            (new_status, task_id, g.user["id"]),
        )
        db.commit()
        flash(f'"{task["title"]}" is now {new_status}.', "success")

    return redirect_to_dashboard()


@app.route("/tasks/<int:task_id>/delete", methods=["POST"])
@login_required
def delete_task(task_id):
    """Delete a task. POST only, so a link or image on another site cannot trigger it."""
    task = get_task_or_404(task_id)

    db = get_db()
    db.execute(
        "DELETE FROM tasks WHERE id = ? AND user_id = ?",
        (task_id, g.user["id"]),
    )
    db.commit()
    flash(f'Task "{task["title"]}" deleted.', "success")
    return redirect_to_dashboard()


# ---------------------------------------------------------------------------
# 7. Error handlers and security headers
# ---------------------------------------------------------------------------

ERROR_MESSAGES = {
    404: "We could not find that page or task.",
    405: "That action is not allowed on this page.",
    413: "The data you sent was too large.",
    500: "Something went wrong on our side. Please try again.",
}


@app.errorhandler(CSRFError)
def handle_csrf_error(error):
    """The hidden CSRF token was missing or wrong (expired form, forged request)."""
    message = "Your form could not be verified. Go back, reload the page and try again."
    return render_template("error.html", code=400, title="Form not verified", message=message), 400


@app.errorhandler(HTTPException)
def handle_http_error(error):
    """Show a friendly page for 404, 405, 500 and other HTTP errors."""
    message = ERROR_MESSAGES.get(error.code, "The request could not be completed.")
    return render_template("error.html", code=error.code, title=error.name, message=message), error.code


@app.after_request
def add_security_headers(response):
    """Add browser-side protections to every response."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; frame-ancestors 'none'; form-action 'self'"
    )
    # Do not let the browser cache pages, so the "Back" button after logout
    # does not show a stored dashboard.
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    return response


if __name__ == "__main__":
    # Debug mode shows detailed errors and must never be used on a public
    # server, so it is only enabled when FLASK_DEBUG=1 is set.
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")
