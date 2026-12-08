"""
Automated tests for the Task Management Application.

Run from the project folder with:
    python -m unittest -v test_app

The tests use a temporary database file, so your real database.db is
never touched. CSRF protection stays ON, exactly as in the real app.
"""

import os
import re
import sqlite3
import tempfile
import unittest

# These must be set BEFORE app.py is imported.
_temp_dir = tempfile.mkdtemp()
os.environ["DATABASE_PATH"] = os.path.join(_temp_dir, "test.db")
os.environ["SECRET_KEY"] = "test-secret-key"

import app as task_app  # noqa: E402


def get_token(client, path):
    """Open a page and read the hidden CSRF token from its HTML."""
    html = client.get(path).get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match, f"No CSRF token found on {path}"
    return match.group(1)


class TaskAppTests(unittest.TestCase):
    def setUp(self):
        # Start every test with empty tables.
        db = sqlite3.connect(task_app.DATABASE)
        db.execute("DELETE FROM tasks")
        db.execute("DELETE FROM users")
        db.commit()
        db.close()

    # ---- helpers -------------------------------------------------------

    def post(self, client, url, data, token_page):
        data = dict(data)
        data["csrf_token"] = get_token(client, token_page)
        return client.post(url, data=data, follow_redirects=True)

    def register(self, client, username="alice", email="alice@example.com", password="password123"):
        return self.post(
            client,
            "/register",
            {"username": username, "email": email, "password": password, "confirm_password": password},
            "/register",
        )

    def login(self, client, identifier="alice", password="password123"):
        return self.post(client, "/login", {"identifier": identifier, "password": password}, "/login")

    def new_user_client(self, username):
        client = task_app.app.test_client()
        self.register(client, username, f"{username}@example.com")
        self.login(client, username)
        return client

    def add_task(self, client, title="Write report", **extra):
        data = {"title": title, "description": "", "priority": "Medium", "due_date": ""}
        data.update(extra)
        return self.post(client, "/tasks/add", data, "/tasks/add")

    def task_id(self, title):
        db = sqlite3.connect(task_app.DATABASE)
        row = db.execute("SELECT id FROM tasks WHERE title = ?", (title,)).fetchone()
        db.close()
        return row[0]

    def task_count(self):
        db = sqlite3.connect(task_app.DATABASE)
        count = db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        db.close()
        return count

    # ---- authentication ------------------------------------------------

    def test_register_login_logout(self):
        client = task_app.app.test_client()
        response = self.register(client)
        self.assertIn("Account created", response.get_data(as_text=True))

        response = self.login(client)
        page = response.get_data(as_text=True)
        self.assertIn("Dashboard", page)
        self.assertIn("alice", page)

        response = self.post(client, "/logout", {}, "/dashboard")
        self.assertIn("You have been logged out", response.get_data(as_text=True))
        self.assertEqual(client.get("/dashboard").status_code, 302)

    def test_password_is_stored_hashed(self):
        client = task_app.app.test_client()
        self.register(client)
        db = sqlite3.connect(task_app.DATABASE)
        stored = db.execute("SELECT password_hash FROM users").fetchone()[0]
        db.close()
        self.assertNotIn("password123", stored)
        self.assertTrue(stored.startswith("pbkdf2:sha256"))

    def test_register_validation(self):
        client = task_app.app.test_client()
        response = self.post(
            client,
            "/register",
            {"username": "a!", "email": "not-an-email", "password": "short", "confirm_password": "other"},
            "/register",
        )
        page = response.get_data(as_text=True)
        self.assertIn("Username must be 3-30", page)
        self.assertIn("valid email", page)
        self.assertIn("at least 8 characters", page)
        self.assertIn("do not match", page)

    def test_duplicate_username_and_email_rejected(self):
        client = task_app.app.test_client()
        self.register(client)
        response = self.register(client, username="ALICE", email="other@example.com")
        self.assertIn("already registered", response.get_data(as_text=True))
        response = self.register(client, username="alice2", email="Alice@Example.com")
        self.assertIn("already registered", response.get_data(as_text=True))

    def test_login_wrong_password_and_unknown_user(self):
        client = task_app.app.test_client()
        self.register(client)
        for identifier, password in (("alice", "wrongpassword"), ("nobody", "password123")):
            response = self.login(client, identifier, password)
            self.assertIn("Invalid username/email or password", response.get_data(as_text=True))

    def test_login_with_email(self):
        client = task_app.app.test_client()
        self.register(client)
        response = self.login(client, "alice@example.com")
        self.assertIn("Dashboard", response.get_data(as_text=True))

    def test_pages_require_login(self):
        client = task_app.app.test_client()
        for path in ("/dashboard", "/tasks/add", "/tasks/1/edit"):
            response = client.get(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertIn("/login", response.headers["Location"])

    # ---- CRUD ----------------------------------------------------------

    def test_create_read_update_delete(self):
        client = self.new_user_client("alice")

        # Create
        response = self.add_task(client, "Write report", description="Quarterly numbers",
                                 priority="High", due_date="2030-01-15")
        page = response.get_data(as_text=True)
        self.assertIn("Task added", page)
        self.assertIn("Write report", page)
        self.assertIn("Due 2030-01-15", page)
        self.assertIn("Quarterly numbers", page)

        # Update
        task_id = self.task_id("Write report")
        response = self.post(
            client,
            f"/tasks/{task_id}/edit",
            {"title": "Write final report", "description": "Updated", "priority": "Low",
             "status": "In Progress", "due_date": "2030-02-01"},
            f"/tasks/{task_id}/edit",
        )
        page = response.get_data(as_text=True)
        self.assertIn("Task updated", page)
        self.assertIn("Write final report", page)
        self.assertIn("Due 2030-02-01", page)

        # Quick status change
        response = self.post(client, f"/tasks/{task_id}/status", {"status": "Completed"}, "/dashboard")
        self.assertIn("is now Completed", response.get_data(as_text=True))

        # Delete
        response = self.post(client, f"/tasks/{task_id}/delete", {}, "/dashboard")
        self.assertIn("deleted", response.get_data(as_text=True))
        self.assertEqual(self.task_count(), 0)

    def test_task_validation(self):
        client = self.new_user_client("alice")
        response = self.add_task(client, title="   ", priority="Urgent", due_date="2030-13-45")
        page = response.get_data(as_text=True)
        self.assertIn("Task title is required", page)
        self.assertIn("choose a priority", page)
        self.assertIn("valid date", page)
        self.assertEqual(self.task_count(), 0)

        response = self.add_task(client, title="x" * 101)
        self.assertIn("at most 100 characters", response.get_data(as_text=True))
        self.assertEqual(self.task_count(), 0)

    def test_invalid_status_rejected(self):
        client = self.new_user_client("alice")
        self.add_task(client, "Task A")
        task_id = self.task_id("Task A")
        response = self.post(client, f"/tasks/{task_id}/status", {"status": "Done!"}, "/dashboard")
        self.assertIn("valid status", response.get_data(as_text=True))

    def test_edit_form_shows_current_values(self):
        client = self.new_user_client("alice")
        self.add_task(client, "Prefilled", description="Some text", priority="High", due_date="2031-05-05")
        task_id = self.task_id("Prefilled")
        page = client.get(f"/tasks/{task_id}/edit").get_data(as_text=True)
        self.assertIn('value="Prefilled"', page)
        self.assertIn("Some text", page)
        self.assertIn('value="2031-05-05"', page)

    def test_html_in_task_is_escaped(self):
        client = self.new_user_client("alice")
        self.add_task(client, "<script>alert(1)</script>")
        page = client.get("/dashboard").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)

    # ---- dashboard -----------------------------------------------------

    def test_dashboard_statistics_come_from_database(self):
        client = self.new_user_client("alice")
        self.add_task(client, "One")
        self.add_task(client, "Two")
        self.add_task(client, "Three")
        self.post(client, f"/tasks/{self.task_id('Two')}/status", {"status": "In Progress"}, "/dashboard")
        self.post(client, f"/tasks/{self.task_id('Three')}/status", {"status": "Completed"}, "/dashboard")

        page = client.get("/dashboard").get_data(as_text=True)
        for label, value in (("Total tasks", 3), ("Pending", 1), ("In progress", 1), ("Completed", 1)):
            pattern = rf'<span class="stat-label">{label}</span>\s*<span class="stat-value">{value}</span>'
            self.assertRegex(page, pattern, label)

    def test_search_and_filters(self):
        client = self.new_user_client("alice")
        self.add_task(client, "Buy milk", priority="Low")
        self.add_task(client, "Fix server", description="urgent bug", priority="High")
        self.add_task(client, "100% done_check", priority="Medium")
        self.post(client, f"/tasks/{self.task_id('Fix server')}/status", {"status": "In Progress"}, "/dashboard")

        page = client.get("/dashboard?q=milk").get_data(as_text=True)
        self.assertIn("Buy milk", page)
        self.assertNotIn("Fix server", page)

        page = client.get("/dashboard?q=urgent").get_data(as_text=True)  # matches description
        self.assertIn("Fix server", page)

        page = client.get("/dashboard?status=In Progress").get_data(as_text=True)
        self.assertIn("Fix server", page)
        self.assertNotIn("Buy milk", page)

        page = client.get("/dashboard?priority=Low").get_data(as_text=True)
        self.assertIn("Buy milk", page)
        self.assertNotIn("Fix server", page)

        page = client.get("/dashboard?priority=High&status=Pending").get_data(as_text=True)
        self.assertIn("No tasks match your search", page)

        # '%' and '_' are searched literally, not as wildcards.
        page = client.get("/dashboard?q=100%25").get_data(as_text=True)
        self.assertIn("100% done_check", page)
        self.assertNotIn("Buy milk", page)

    def test_sql_injection_attempts_are_harmless(self):
        client = self.new_user_client("alice")
        self.add_task(client, "Keep me")
        for payload in ("' OR '1'='1", "'; DROP TABLE tasks; --", "x' UNION SELECT 1,2,3,4,5,6,7 --"):
            response = client.get("/dashboard", query_string={"q": payload, "status": payload, "priority": payload})
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.task_count(), 1)

        # Injection through the login form must not log anyone in.
        anon = task_app.app.test_client()
        response = self.login(anon, "' OR '1'='1' --", "anything")
        self.assertIn("Invalid username/email or password", response.get_data(as_text=True))

    def test_invalid_filter_values_are_ignored(self):
        client = self.new_user_client("alice")
        self.add_task(client, "Visible")
        page = client.get("/dashboard?status=Nonsense&priority=Nonsense").get_data(as_text=True)
        self.assertIn("Visible", page)

    # ---- authorization (users cannot touch each other's tasks) ---------

    def test_user_cannot_access_another_users_tasks(self):
        alice = self.new_user_client("alice")
        bob = self.new_user_client("bob")
        self.add_task(alice, "Alice secret")
        alice_task = self.task_id("Alice secret")

        # Bob's dashboard does not list Alice's task.
        self.assertNotIn("Alice secret", bob.get("/dashboard").get_data(as_text=True))

        # Bob guesses Alice's task id in every URL: all answer 404.
        self.assertEqual(bob.get(f"/tasks/{alice_task}/edit").status_code, 404)
        for path, data in (
            (f"/tasks/{alice_task}/edit", {"title": "Hacked", "priority": "Low", "status": "Completed"}),
            (f"/tasks/{alice_task}/status", {"status": "Completed"}),
            (f"/tasks/{alice_task}/delete", {}),
        ):
            data = dict(data, csrf_token=get_token(bob, "/dashboard"))
            self.assertEqual(bob.post(path, data=data).status_code, 404, path)

        # Alice's task is unchanged.
        db = sqlite3.connect(task_app.DATABASE)
        row = db.execute("SELECT title, status FROM tasks WHERE id = ?", (alice_task,)).fetchone()
        db.close()
        self.assertEqual(row, ("Alice secret", "Pending"))

    def test_statistics_are_per_user(self):
        alice = self.new_user_client("alice")
        bob = self.new_user_client("bob")
        self.add_task(alice, "A1")
        self.add_task(alice, "A2")
        page = bob.get("/dashboard").get_data(as_text=True)
        self.assertRegex(page, r'<span class="stat-label">Total tasks</span>\s*<span class="stat-value">0</span>')

    def test_nonexistent_task_is_404(self):
        client = self.new_user_client("alice")
        self.assertEqual(client.get("/tasks/99999/edit").status_code, 404)

    # ---- security ------------------------------------------------------

    def test_post_without_csrf_token_is_rejected(self):
        client = self.new_user_client("alice")
        self.add_task(client, "Protected")
        task_id = self.task_id("Protected")

        for path, data in (
            ("/tasks/add", {"title": "No token", "priority": "Low"}),
            (f"/tasks/{task_id}/status", {"status": "Completed"}),
            (f"/tasks/{task_id}/delete", {}),
            ("/logout", {}),
        ):
            response = client.post(path, data=data)
            self.assertEqual(response.status_code, 400, path)
        self.assertEqual(self.task_count(), 1)

        anon = task_app.app.test_client()
        response = anon.post("/login", data={"identifier": "alice", "password": "password123"})
        self.assertEqual(response.status_code, 400)

    def test_delete_and_logout_reject_get(self):
        client = self.new_user_client("alice")
        self.add_task(client, "Safe")
        task_id = self.task_id("Safe")
        self.assertEqual(client.get(f"/tasks/{task_id}/delete").status_code, 405)
        self.assertEqual(client.get("/logout").status_code, 405)
        self.assertEqual(self.task_count(), 1)

    def test_next_redirect_is_limited_to_dashboard(self):
        client = self.new_user_client("alice")
        self.add_task(client, "Redirect test")
        task_id = self.task_id("Redirect test")
        for evil in ("https://evil.example", "//evil.example", "/dashboard\\evil", "/other"):
            data = {"status": "Completed", "next": evil, "csrf_token": get_token(client, "/dashboard")}
            response = client.post(f"/tasks/{task_id}/status", data=data)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.headers["Location"], "/dashboard", evil)

        data = {"status": "Pending", "next": "/dashboard?status=Pending", "csrf_token": get_token(client, "/dashboard")}
        response = client.post(f"/tasks/{task_id}/status", data=data)
        self.assertEqual(response.headers["Location"], "/dashboard?status=Pending")

    def test_security_headers_present(self):
        client = task_app.app.test_client()
        response = client.get("/login")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_foreign_key_is_enforced(self):
        with task_app.app.app_context():
            db = task_app.get_db()
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO tasks (user_id, title) VALUES (?, ?)", (9999, "Orphan"))

    def test_deleting_a_user_deletes_their_tasks(self):
        client = self.new_user_client("alice")
        self.add_task(client, "Cascade me")
        with task_app.app.app_context():
            db = task_app.get_db()
            db.execute("DELETE FROM users WHERE username = 'alice'")
            db.commit()
        self.assertEqual(self.task_count(), 0)

    def test_error_pages_render(self):
        client = task_app.app.test_client()
        response = client.get("/does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertIn("404", response.get_data(as_text=True))

    def test_overdue_marker(self):
        client = self.new_user_client("alice")
        self.add_task(client, "Old task", due_date="2000-01-01")
        self.add_task(client, "Old done task", due_date="2000-01-01")
        self.post(client, f"/tasks/{self.task_id('Old done task')}/status", {"status": "Completed"}, "/dashboard")
        page = client.get("/dashboard").get_data(as_text=True)
        self.assertEqual(page.count("(overdue)"), 1)


if __name__ == "__main__":
    unittest.main()
