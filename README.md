# Task Management Application

A full-stack task manager built with **Flask**, **SQLite**, HTML, CSS and JavaScript.
Users register, log in, and manage their own tasks: create, view, edit, delete, and track progress.

## Features

- Registration, login and logout with session-based authentication
- Passwords hashed with Werkzeug (never stored as plain text)
- Task CRUD: title, description, priority (Low / Medium / High), optional due date
- Status: Pending, In Progress, Completed (change it from the dashboard drop-down or the edit page)
- Dashboard with statistics counted from the database, search, status filter and priority filter
- Delete confirmation, flash messages, responsive dark interface
- Each user can only see and change their own tasks

## Project structure

```
task_management_app/
├── app.py               # All backend code: config, database, routes, validation
├── requirements.txt     # Flask, Flask-WTF
├── test_app.py          # Automated tests (optional to run)
├── README.md
├── .gitignore
├── database.db          # Created automatically on first run
├── secret.key           # Created automatically on first run (keep private)
├── templates/
│   ├── base.html        # Shared page layout (navigation, flash messages)
│   ├── login.html
│   ├── register.html
│   ├── dashboard.html
│   ├── add_task.html
│   ├── edit_task.html
│   ├── _task_form.html  # Form fields shared by add and edit pages
│   ├── _icons.html      # Small inline SVG icons
│   └── error.html       # Friendly 400 / 404 / 405 / 500 page
└── static/
    ├── css/style.css
    ├── js/script.js
    └── images/favicon.svg
```

## Installation (Windows, Command Prompt)

You need Python 3.9 or newer. Check with `python --version`.

```
cd path\to\task_management_app
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5000** in your browser. Stop the server with `Ctrl + C`.

- The database file `database.db` and the tables are created automatically on first start.
- Next time, you only need: `venv\Scripts\activate` then `python app.py`.
- Optional debug mode (detailed errors, auto reload): `set FLASK_DEBUG=1` before `python app.py`. Never use it on a public server.
- To start with a clean database, stop the server and delete `database.db`.

## Running the automated tests

```
venv\Scripts\activate
python -m unittest -v test_app
```

The tests use a temporary database, so your `database.db` is not touched.

## Manual testing checklist

Start with the server running and a fresh `database.db`.

### Authentication

| # | Steps | Expected result |
|---|-------|-----------------|
| 1 | Open `/dashboard` without logging in | Redirected to the login page with "Please log in to continue." |
| 2 | Register with username `alice`, email `alice@example.com`, password `password123` (twice) | Redirected to login with "Account created." |
| 3 | Register again with the same username or the same email | Error: "That username or email is already registered." |
| 4 | Register with a 5-character password, or different confirmation | Error message for each problem; no account created |
| 5 | Register with an invalid email such as `abc` or username `a!` | Validation error; no account created |
| 6 | Log in with a wrong password | "Invalid username/email or password." |
| 7 | Log in as `alice` (or with her email) and the correct password | Dashboard opens, "Welcome back!" shown, username in the top bar |
| 8 | Click **Log out** | Login page with "You have been logged out." |
| 9 | After logout, press the browser Back button, then open `/dashboard` | Login page appears (dashboard is not shown) |
| 10 | While logged in, open `/login` or `/register` | Redirected to the dashboard |

### Create

| # | Steps | Expected result |
|---|-------|-----------------|
| 11 | Click **Add task**, enter title "Write report", description, priority High, a due date, and save | "Task added." The card appears with a red High badge and the due date |
| 12 | Add a task with an empty title (browser check may stop you; if so, remove `required` in developer tools to test the server check) | "Task title is required." and the form keeps your input |
| 13 | Add tasks with Low and Medium priority | Green Low and yellow Medium badges |

### Read and dashboard

| # | Steps | Expected result |
|---|-------|-----------------|
| 14 | Look at the dashboard after adding 3 tasks | Total = 3, Pending = 3, In progress = 0, Completed = 0 |
| 15 | Change one task to **In Progress** using the drop-down on its card | "...is now In Progress." Pending = 2, In progress = 1 |
| 16 | Change another task to **Completed** | Completed = 1, its title is crossed out |
| 17 | Type part of a title in the search box and press **Search** | Only matching tasks are listed; statistics stay the same |
| 18 | Search for a word that is only in a description | That task is found |
| 19 | Choose a status in the status filter | Only tasks with that status are listed |
| 20 | Choose a priority in the priority filter | Only tasks with that priority are listed |
| 21 | Combine search, status and priority, then click **Clear** | Combined results shown, then the full list returns |
| 22 | Set a due date in the past on a task that is not completed | The task shows the date in red with "(overdue)" |

### Update

| # | Steps | Expected result |
|---|-------|-----------------|
| 23 | Click **Edit** on a task | The form is filled with the current values |
| 24 | Change title, description, priority, due date and status, then **Save changes** | "Task updated." The card shows the new values |
| 25 | Clear the due date and save | The card shows "No due date" |

### Delete

| # | Steps | Expected result |
|---|-------|-----------------|
| 26 | Click **Delete**, then **Cancel** in the confirmation box | Nothing is deleted |
| 27 | Click **Delete**, then **OK** | Task removed, message "Task ... deleted.", statistics update |

### Responsive design

| # | Steps | Expected result |
|---|-------|-----------------|
| 28 | Resize the browser window (or press `F12` and use device mode) from wide to about 375 px | Statistics go from 4 columns to 2, filters stack, cards become one column, no sideways scrolling |

## Testing authorization (users must not see each other's tasks)

1. Log in as `alice` and add a task titled "Alice secret".
2. Look at the browser address bar when you click **Edit** on it. Note the number, for example `/tasks/1/edit`.
3. Log out, register a second user `bob`, and log in as `bob`.
4. Check that Bob's dashboard shows 0 tasks and does not list "Alice secret".
5. In the address bar, open `http://127.0.0.1:5000/tasks/1/edit` (use Alice's task number).
   **Expected:** a 404 "We could not find that page or task." page. Bob cannot read or edit it.
6. Log back in as `alice`. **Expected:** the task is still there and unchanged.
7. Edit and delete for another user's task are protected the same way. They are POST requests, and the automated tests (`test_user_cannot_access_another_users_tasks`) try all of them as a second user.

## Testing security behavior

| Check | How | Expected result |
|-------|-----|-----------------|
| Password hashing | Open `database.db` with any SQLite viewer and read `users.password_hash` | A long string starting with `pbkdf2:sha256`, not your password |
| SQL injection | Search for `' OR '1'='1` or log in with it as the username | No error and no extra data; login fails |
| XSS | Add a task titled `<b>test</b>` | The text `<b>test</b>` is displayed literally, not as bold |
| CSRF | Run the automated tests (`test_post_without_csrf_token_is_rejected`) | POST requests without the hidden token get a 400 page |
| Delete via link | Open `http://127.0.0.1:5000/tasks/1/delete` in the address bar | "405 - Method Not Allowed"; nothing is deleted |

## How the code works (guide for explaining the project)

**Request flow.** The browser sends a request, Flask finds the matching route in `app.py`, the route runs SQL against SQLite, then the route renders a Jinja template (HTML) or redirects.

**Authentication.**
- `register()` validates the input, hashes the password with `generate_password_hash`, and inserts the user. The `UNIQUE` columns stop duplicate usernames and emails.
- `login()` finds the user with a parameterized query and checks the password with `check_password_hash`. On success it calls `session.clear()` and stores only `user_id` in the signed session cookie.
- `load_logged_in_user()` runs before every request and loads the user from the database into `g.user`.
- `@login_required` redirects anonymous visitors to the login page.
- Logout is a POST form (with a CSRF token) that clears the session.

**Authorization.** Every query that touches tasks includes `AND user_id = ?` with the logged-in user's id. `get_task_or_404()` is used by edit, status and delete, so changing a task id in the URL finds nothing and returns 404. The UPDATE and DELETE statements repeat the `user_id` condition as a second safety layer.

**Database.** Two tables, `users` and `tasks`. `tasks.user_id` is a foreign key to `users.id` (with `ON DELETE CASCADE`). `PRAGMA foreign_keys = ON` is switched on for every connection because SQLite does not enforce foreign keys otherwise. `CHECK` constraints only allow the valid statuses and priorities.

**Dashboard.** Statistics come from `SELECT status, COUNT(*) ... GROUP BY status`. The task list query is built from fixed SQL fragments plus `?` placeholders, so search text and filters never become part of the SQL text. Search characters `%` and `_` are escaped so they are searched literally.

**Validation.** Done on the server in `validate_registration()` and `read_task_form()`: lengths, allowed characters, allowed status/priority values, and real calendar dates. HTML attributes like `required` and `maxlength` are only a convenience; the server never trusts them.

**Security measures.**
- Password hashing (PBKDF2-SHA256 through Werkzeug)
- Parameterized SQL everywhere (no string-built SQL with user data)
- CSRF tokens on every POST form (Flask-WTF `CSRFProtect`)
- Jinja auto-escaping prevents XSS (no `|safe` anywhere)
- Session cookie is `HttpOnly` and `SameSite=Lax`; the secret key is random and not in the source code
- Delete and logout accept POST only
- The `next` redirect value is accepted only if it points to our own dashboard (no open redirect)
- Security headers: Content-Security-Policy, X-Frame-Options, X-Content-Type-Options, no caching of pages
- Request size limit (64 KB)

**Design choices to mention.**
- Password hashing method is set to `pbkdf2:sha256` explicitly so it works on every Windows Python build.
- One `app.py` keeps the project easy to follow for its size. A bigger project would split it into blueprints.
- Plain `sqlite3` instead of an ORM keeps the SQL visible and easy to explain.
- JavaScript is optional: the app works without it, but the status drop-down then needs a Save button (shown via `<noscript>`), and the delete confirmation only appears with JavaScript on.

## Known limitations (honest review notes)

- No login rate limiting or account lockout, so repeated password guessing is not slowed down.
- No password reset, email verification, or "change password" page.
- Registration tells the visitor when a username or email is already taken (it helps users but allows guessing which emails are registered).
- The delete confirmation uses a JavaScript `confirm()` box; with JavaScript disabled, delete happens without confirmation.
- The session cookie has no `Secure` flag because the app runs over plain HTTP locally. Behind HTTPS, set `SESSION_COOKIE_SECURE = True`.
- Flask's built-in server is for development. For real deployment use a production server such as Waitress (works on Windows) and set the `SECRET_KEY` environment variable.
- No pagination, so a user with thousands of tasks gets one long page.
- No database migration tool; changing the schema later means editing the tables by hand or recreating the database.
- Due dates in the past are allowed on purpose (so old tasks can be recorded and shown as overdue).
