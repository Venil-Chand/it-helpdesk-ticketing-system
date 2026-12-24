"""
Tests for the public demonstration mode (helpdesk/demo.py).

Every application here is built with create_app(environ=...), so .env is
never read. The shared database (database.DB_PATH) and the demo folder are
temporary for each test. The demo must:

* change nothing at all unless HELPDESK_DEMO_MODE=1;
* give each visitor a private copy that nobody else can see;
* never allow password sign-in, password changes or account changes;
* keep every role and ownership rule of the real application;
* delete copies on logout and after their lifetime, and cap their number.
"""

import itertools
import os
import re
import sqlite3
import stat
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import database
import migrations
import security_config
from helpdesk import create_app, demo, demo_data
from security_helpers import PRODUCTION_ENV, TESTING_ENV

_addresses = itertools.count(1)


def unique_address():
    number = next(_addresses)
    return f"10.77.{number // 256 % 256}.{number % 256}"


class DemoTestCase(unittest.TestCase):
    """A temporary shared database and demo folder for every test."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)

        self.shared_db = str(self.temp / "shared.db")
        migrations.migrate(self.shared_db)

        db_patch = patch.object(database, "DB_PATH", self.shared_db)
        db_patch.start()
        self.addCleanup(db_patch.stop)

        self.demo_dir = self.temp / "demo"

    def demo_env(self, **extra):
        return {
            **TESTING_ENV,
            "HELPDESK_DEMO_MODE": "1",
            "HELPDESK_DEMO_DIR": str(self.demo_dir),
            **extra,
        }

    def make_app(self, csrf=False, **extra):
        return create_app(
            environ=self.demo_env(**extra),
            config={"TESTING": True, "WTF_CSRF_ENABLED": csrf},
        )

    def client(self, app):
        client = app.test_client()
        client.environ_base["REMOTE_ADDR"] = unique_address()
        return client

    def start(self, client, role):
        return client.post("/demo/start", data={"role": role})

    def sandbox_files(self):
        if not self.demo_dir.exists():
            return []
        return sorted(path for path in self.demo_dir.iterdir()
                      if path.name.endswith(demo.SANDBOX_SUFFIX))

    def sandbox_of(self, client):
        with client.session_transaction() as sess:
            name = sess.get(demo.SESSION_KEY)
        return self.demo_dir / (name + demo.SANDBOX_SUFFIX) if name else None

    def query(self, path, sql, params=()):
        with closing(sqlite3.connect(path)) as conn:
            return conn.execute(sql, params).fetchall()


# ---------------------------------------------------
# OFF BY DEFAULT
# ---------------------------------------------------

class DemoOffByDefaultTests(DemoTestCase):

    def test_no_demo_routes_or_page_changes_without_the_flag(self):
        app = create_app(environ=dict(TESTING_ENV),
                         config={"TESTING": True})

        self.assertNotIn("demo", app.blueprints)
        self.assertNotIn(demo.SETTINGS_KEY, app.extensions)

        client = self.client(app)
        self.assertEqual(client.post("/demo/start",
                                     data={"role": "admin"}).status_code,
                         404)

        page = client.get("/login").get_data(as_text=True)
        self.assertIn('name="password"', page)
        self.assertNotIn("Explore the demo", page)
        self.assertNotIn("Public demo", page)

    def test_zero_also_means_off(self):
        app = create_app(environ={**TESTING_ENV, "HELPDESK_DEMO_MODE": "0"},
                         config={"TESTING": True})
        self.assertNotIn("demo", app.blueprints)

    def test_get_db_uses_the_shared_database_without_a_sandbox(self):
        self.assertIsNone(database.active_sandbox_path())

        with closing(database.get_db()) as conn:
            path = conn.execute("PRAGMA database_list").fetchone()[2]
            pages = conn.execute("PRAGMA max_page_count").fetchone()[0]

        self.assertEqual(os.path.realpath(path),
                         os.path.realpath(self.shared_db))
        self.assertGreater(pages, database.SANDBOX_MAX_PAGES)


# ---------------------------------------------------
# SETTINGS
# ---------------------------------------------------

class DemoSettingsTests(DemoTestCase):

    def load(self, **values):
        return demo.load_demo_settings({
            "HELPDESK_DEMO_MODE": "1",
            "HELPDESK_DEMO_DIR": str(self.demo_dir),
            **values,
        })

    def assert_refused(self, fragment, **values):
        with self.assertRaises(security_config.ConfigurationError) as caught:
            self.load(**values)
        self.assertIn(fragment, str(caught.exception))

    def test_defaults(self):
        settings = self.load()
        self.assertEqual(settings.directory, self.demo_dir)
        self.assertEqual(settings.ttl, timedelta(minutes=60))
        self.assertEqual(settings.max_sandboxes, 100)
        self.assertTrue(settings.source_url.startswith("https://github.com/"))

    def test_only_one_and_zero_are_accepted(self):
        for value in ("yes", "true", "2", "on"):
            with self.subTest(value=value):
                self.assert_refused("HELPDESK_DEMO_MODE",
                                    HELPDESK_DEMO_MODE=value)

    def test_folder_is_required_absolute_and_outside_the_code(self):
        self.assert_refused("is required", HELPDESK_DEMO_DIR="")
        self.assert_refused("absolute", HELPDESK_DEMO_DIR="demo-data")
        self.assert_refused("outside", HELPDESK_DEMO_DIR=str(
            demo.PROJECT_ROOT / "instance" / "demo"))
        self.assert_refused("outside",
                            HELPDESK_DEMO_DIR=str(demo.PROJECT_ROOT))

        not_a_folder = self.temp / "file"
        not_a_folder.write_text("x")
        self.assert_refused("folder", HELPDESK_DEMO_DIR=str(not_a_folder))

    def test_limits_must_be_in_range(self):
        for value in ("0", "4", "241", "-5", "ten", "1.5"):
            with self.subTest(ttl=value):
                self.assert_refused("HELPDESK_DEMO_TTL_MINUTES",
                                    HELPDESK_DEMO_TTL_MINUTES=value)

        for value in ("0", "1001", "lots"):
            with self.subTest(maximum=value):
                self.assert_refused("HELPDESK_DEMO_MAX_SANDBOXES",
                                    HELPDESK_DEMO_MAX_SANDBOXES=value)

        settings = self.load(HELPDESK_DEMO_TTL_MINUTES="5",
                             HELPDESK_DEMO_MAX_SANDBOXES="1000")
        self.assertEqual(settings.ttl_minutes, 5)
        self.assertEqual(settings.max_sandboxes, 1000)

    def test_source_link_must_be_plain_https(self):
        for value in ("http://example.org", "javascript:alert(1)",
                      "https://example.org/a b", "https://x/\"><script>"):
            with self.subTest(url=value):
                self.assert_refused("HELPDESK_DEMO_SOURCE_URL",
                                    HELPDESK_DEMO_SOURCE_URL=value)

    def test_real_email_delivery_is_refused(self):
        self.assert_refused("never sends email",
                            NOTIFICATION_DELIVERY="smtp")
        self.assertIsNotNone(self.load(NOTIFICATION_DELIVERY="local"))

    def test_unsafe_settings_stop_the_application(self):
        with self.assertRaises(security_config.ConfigurationError):
            create_app(environ={**TESTING_ENV, "HELPDESK_DEMO_MODE": "1"})

    def test_production_security_still_applies_in_demo_mode(self):
        app = create_app(environ={
            **PRODUCTION_ENV,
            "HELPDESK_DEMO_MODE": "1",
            "HELPDESK_DEMO_DIR": str(self.demo_dir),
        })

        self.assertTrue(app.config["SESSION_COOKIE_SECURE"])
        self.assertEqual(app.config["SESSION_COOKIE_NAME"],
                         security_config.PRODUCTION_SESSION_COOKIE_NAME)

        client = app.test_client()
        response = client.get("/login", base_url="http://helpdesk.test")
        self.assertEqual(response.status_code, 400)


# ---------------------------------------------------
# STARTING THE DEMO
# ---------------------------------------------------

class DemoStartTests(DemoTestCase):

    def setUp(self):
        super().setUp()
        self.app = self.make_app()

    def test_login_page_offers_roles_instead_of_a_password_form(self):
        page = self.client(self.app).get("/login").get_data(as_text=True)

        self.assertIn("Explore the demo", page)
        for role in ("user", "technician", "admin"):
            self.assertIn(f'name="role" value="{role}"', page)
        self.assertNotIn('name="password"', page)

    def test_each_role_signs_in_as_its_fictional_account(self):
        for role, username in demo.ROLE_ACCOUNTS.items():
            with self.subTest(role=role):
                client = self.client(self.app)
                response = self.start(client, role)

                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/"))

                page = client.get("/").get_data(as_text=True)
                self.assertIn(username, page)
                self.assertIn("Public demo", page)
                self.assertIn("Inbox (simulated)", page)

    def test_copy_is_private_owner_only_and_in_the_demo_folder(self):
        client = self.client(self.app)
        self.start(client, "user")

        path = self.sandbox_of(client)
        self.assertEqual(self.sandbox_files(), [path])
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.demo_dir.stat().st_mode), 0o700)

        # The shared database never receives visitor data
        for table in ("users", "tickets", "comments", "notifications"):
            self.assertEqual(
                self.query(self.shared_db, f"SELECT COUNT(*) FROM {table}"),
                [(0,)]
            )

        self.assertEqual(
            self.query(path, "PRAGMA user_version"),
            [(migrations.SCHEMA_VERSION,)]
        )

    def test_unknown_role_starts_nothing(self):
        client = self.client(self.app)

        for role in ("", "root", "Admin", "../admin"):
            with self.subTest(role=role):
                response = self.start(client, role)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(
                    response.headers["Location"].endswith("/login"))

        self.assertEqual(self.sandbox_files(), [])
        self.assertEqual(client.get("/").status_code, 302)

    def test_start_requires_a_csrf_token(self):
        app = self.make_app(csrf=True)
        response = self.start(self.client(app), "admin")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.sandbox_files(), [])

    def test_starting_again_replaces_the_previous_copy(self):
        client = self.client(self.app)
        self.start(client, "user")
        first = self.sandbox_of(client)

        self.start(client, "technician")
        second = self.sandbox_of(client)

        self.assertNotEqual(first, second)
        self.assertFalse(first.exists())
        self.assertEqual(self.sandbox_files(), [second])

    def test_busy_demo_refuses_new_copies(self):
        app = self.make_app(HELPDESK_DEMO_MAX_SANDBOXES="2")

        for _ in range(2):
            self.assertEqual(self.start(self.client(app), "user").status_code,
                             302)

        client = self.client(app)
        response = self.start(client, "user")

        self.assertEqual(response.status_code, 503)
        self.assertIn("busy", response.get_data(as_text=True))
        self.assertEqual(len(self.sandbox_files()), 2)
        self.assertEqual(client.get("/").status_code, 302)

    def test_start_is_rate_limited_per_address(self):
        client = self.client(self.app)
        statuses = [self.start(client, "user").status_code
                    for _ in range(6)]

        self.assertEqual(statuses[:5], [302] * 5)
        self.assertEqual(statuses[5], 429)

    def test_rate_limited_visitors_get_a_plain_explanation(self):
        client = self.client(self.app)
        for _ in range(5):
            self.start(client, "user")

        response = self.start(client, "user")

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "60")
        self.assertTrue(response.content_type.startswith("text/plain"))
        self.assertIn("Please wait a minute",
                      response.get_data(as_text=True))
        self.assertNotIn("per 1 minute", response.get_data(as_text=True))

    def test_failed_creation_leaves_nothing_behind(self):
        client = self.client(self.app)

        with patch.object(demo_data, "populate",
                          side_effect=sqlite3.OperationalError("boom")):
            response = self.start(client, "user")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(list(self.demo_dir.iterdir()), [])
        self.assertEqual(client.get("/").status_code, 302)


# ---------------------------------------------------
# ISOLATION AND RESTRICTIONS
# ---------------------------------------------------

class DemoIsolationTests(DemoTestCase):

    def setUp(self):
        super().setUp()
        self.app = self.make_app()

    def ticket_count(self, client):
        return self.query(self.sandbox_of(client),
                          "SELECT COUNT(*) FROM tickets")[0][0]

    def test_visitors_never_see_each_others_changes(self):
        alice, bob = self.client(self.app), self.client(self.app)
        self.start(alice, "user")
        self.start(bob, "user")
        before = self.ticket_count(bob)

        response = alice.post("/tickets/new", data={
            "title": "Only Alice should see this",
            "description": "Private to one visitor",
            "priority": "High",
        })
        self.assertEqual(response.status_code, 302)

        self.assertEqual(self.ticket_count(alice), before + 1)
        self.assertEqual(self.ticket_count(bob), before)
        self.assertNotIn("Only Alice should see this",
                         bob.get("/").get_data(as_text=True))
        self.assertIn("Only Alice should see this",
                      alice.get("/").get_data(as_text=True))

    def test_the_request_hook_never_leaks_a_sandbox(self):
        client = self.client(self.app)
        self.start(client, "technician")
        client.get("/")

        self.assertIsNone(database.active_sandbox_path())

    def test_sandbox_connections_are_size_capped(self):
        client = self.client(self.app)
        self.start(client, "user")
        token = database.use_sandbox(str(self.sandbox_of(client)))

        try:
            with closing(database.get_db()) as conn:
                pages = conn.execute("PRAGMA max_page_count").fetchone()[0]
        finally:
            database.reset_sandbox(token)

        self.assertEqual(pages, database.SANDBOX_MAX_PAGES)

    def test_password_sign_in_is_refused(self):
        client = self.client(self.app)
        response = client.post("/login", data={
            "username": demo_data.ADMIN, "password": "anything at all"
        }, follow_redirects=True)

        self.assertIn("Password sign-in is turned off",
                      response.get_data(as_text=True))
        with client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_session_without_a_copy_is_discarded(self):
        client = self.client(self.app)

        with client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["session_version"] = 1
            sess["issued_at"] = int(datetime.now().timestamp())

        response = client.get("/")
        self.assertEqual(response.status_code, 302)
        with client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_forged_copy_names_are_never_opened(self):
        outside = self.temp / "outside.sqlite3"
        migrations.migrate(str(outside))

        for name in ("../outside", "x", "0000000001-" + "0" * 31,
                     str(outside), 12345, None):
            with self.subTest(name=name):
                client = self.client(self.app)
                with client.session_transaction() as sess:
                    sess[demo.SESSION_KEY] = name
                    sess["user_id"] = 1
                    sess["session_version"] = 1
                    sess["issued_at"] = int(datetime.now().timestamp())

                self.assertEqual(client.get("/").status_code, 302)

        self.assertTrue(outside.exists())

    def test_password_changes_are_refused(self):
        client = self.client(self.app)
        self.start(client, "user")
        path = self.sandbox_of(client)
        before = self.query(path, "SELECT password_hash FROM users")

        response = client.post("/account/password", data={
            "current_password": "x",
            "new_password": "a-completely-new-long-password",
            "confirm_password": "a-completely-new-long-password",
        }, follow_redirects=True)

        self.assertIn("Passwords cannot be changed",
                      response.get_data(as_text=True))
        self.assertEqual(self.query(path, "SELECT password_hash FROM users"),
                         before)

    def test_admin_account_changes_are_refused(self):
        client = self.client(self.app)
        self.start(client, "admin")
        path = self.sandbox_of(client)
        before = self.query(path, "SELECT * FROM users ORDER BY id")
        riley = self.query(path, "SELECT id FROM users WHERE username = ?",
                           ("riley.tech",))[0][0]

        requests = (
            ("/admin/users/new", {"username": "intruder", "role": "admin",
                                  "password": "x" * 20,
                                  "confirm_password": "x" * 20}),
            (f"/admin/users/{riley}/role", {"role": "admin"}),
            (f"/admin/users/{riley}/active", {"active": "0"}),
            (f"/admin/users/{riley}/password", {"password": "y" * 20,
                                                "confirm_password": "y" * 20}),
        )

        for url, form in requests:
            with self.subTest(url=url):
                response = client.post(url, data=form, follow_redirects=True)
                self.assertIn("Account changes are turned off",
                              response.get_data(as_text=True))

        self.assertEqual(self.query(path, "SELECT * FROM users ORDER BY id"),
                         before)

    def test_admin_can_read_users_and_audit_log(self):
        client = self.client(self.app)
        self.start(client, "admin")

        users = client.get("/admin/users")
        self.assertEqual(users.status_code, 200)
        self.assertIn("kim.contractor", users.get_data(as_text=True))
        self.assertIn("turned off in this public demo",
                      users.get_data(as_text=True))

        self.assertEqual(client.get("/admin/audit").status_code, 200)

    def test_roles_are_enforced_inside_the_copy(self):
        technician = self.client(self.app)
        self.start(technician, "technician")
        self.assertEqual(technician.get("/admin/users").status_code, 403)

        user = self.client(self.app)
        self.start(user, "user")
        self.assertEqual(user.get("/admin/users").status_code, 403)

        path = self.sandbox_of(user)
        others = self.query(
            path, "SELECT id FROM tickets WHERE created_by != ?",
            (demo_data.REQUESTER,))
        self.assertTrue(others)

        for (ticket_id,) in others:
            self.assertEqual(user.get(f"/tickets/{ticket_id}").status_code,
                             404)

        response = user.post(f"/tickets/{others[0][0]}/update",
                             data={"status": "Closed", "assigned_to": ""})
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(
            self.query(path, "SELECT status FROM tickets WHERE id = ?",
                       (others[0][0],))[0][0],
            "Closed"
        )

    def test_staff_can_work_tickets_in_their_copy(self):
        client = self.client(self.app)
        self.start(client, "technician")
        path = self.sandbox_of(client)
        ticket_id = self.query(
            path, "SELECT id FROM tickets WHERE status = 'Open' "
                  "AND assigned_to IS NULL ORDER BY id LIMIT 1")[0][0]

        client.post(f"/tickets/{ticket_id}/update", data={
            "status": "In Progress", "assigned_to": demo_data.TECHNICIAN})
        client.post(f"/tickets/{ticket_id}/comment",
                    data={"content": "On my way."})

        row = self.query(path, "SELECT status, assigned_to FROM tickets "
                               "WHERE id = ?", (ticket_id,))[0]
        self.assertEqual(row, ("In Progress", demo_data.TECHNICIAN))
        self.assertTrue(self.query(
            path, "SELECT 1 FROM comments WHERE ticket_id = ? AND "
                  "content = 'On my way.'", (ticket_id,)))


# ---------------------------------------------------
# ENDING THE DEMO
# ---------------------------------------------------

class DemoLifetimeTests(DemoTestCase):

    def setUp(self):
        super().setUp()
        self.app = self.make_app(HELPDESK_DEMO_TTL_MINUTES="30")

    def test_logout_deletes_the_copy(self):
        client = self.client(self.app)
        self.start(client, "admin")
        path = self.sandbox_of(client)

        response = client.post("/logout", follow_redirects=True)

        self.assertIn("was deleted", response.get_data(as_text=True))
        self.assertFalse(path.exists())
        self.assertEqual(client.get("/").status_code, 302)

    def test_logout_requires_a_csrf_token(self):
        app = self.make_app(csrf=True)
        client = self.client(app)
        with patch("flask_wtf.csrf.CSRFProtect.protect"):
            self.start(client, "user")
        path = self.sandbox_of(client)

        self.assertEqual(client.post("/logout").status_code, 400)
        self.assertTrue(path.exists())

    def test_expired_copy_signs_the_visitor_out_and_is_deleted(self):
        client = self.client(self.app)
        self.start(client, "user")
        path = self.sandbox_of(client)
        later = int(datetime.now().timestamp()) + 31 * 60

        with patch("helpdesk.clock.current_time", return_value=later):
            response = client.get("/", follow_redirects=True)

        self.assertIn("Your demo session has ended",
                      response.get_data(as_text=True))
        self.assertFalse(path.exists())

    def test_sweep_removes_only_expired_copies_and_leftovers(self):
        settings = demo.get_demo_settings(self.app)
        now = int(datetime.now().timestamp())

        fresh, _ = demo.create_sandbox(settings, now)
        old, _ = demo.create_sandbox(settings, now - 31 * 60)
        stale = self.demo_dir / f"{now - 3600:010d}-{'a' * 32}.creating"
        stale.write_text("")
        stale_journal = self.demo_dir / f"{stale.name}-journal"
        stale_journal.write_text("")
        busy = self.demo_dir / f"{now:010d}-{'b' * 32}.creating"
        busy.write_text("")
        unrelated = self.demo_dir / "keep-me.sqlite3"
        unrelated.write_text("")

        self.assertEqual(demo.sweep(settings, now), 1)

        self.assertTrue(fresh.path.exists())
        self.assertFalse(old.path.exists())
        self.assertFalse(stale.exists())
        self.assertFalse(stale_journal.exists())
        self.assertTrue(busy.exists())
        self.assertTrue(unrelated.exists())

    def test_sweep_command(self):
        settings = demo.get_demo_settings(self.app)
        now = int(datetime.now().timestamp())
        demo.create_sandbox(settings, now - 31 * 60)

        result = self.app.test_cli_runner().invoke(args=["demo-sweep"])

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Removed 1 expired demo copies; 0 active", result.output)
        self.assertEqual(self.sandbox_files(), [])

    def test_banner_shows_the_time_left(self):
        client = self.client(self.app)
        self.start(client, "user")

        page = client.get("/").get_data(as_text=True)
        self.assertRegex(page, r"deleted in about (30|29) minutes")


# ---------------------------------------------------
# SIMULATED INBOX
# ---------------------------------------------------

class DemoInboxTests(DemoTestCase):

    def setUp(self):
        super().setUp()
        self.app = self.make_app()

    def test_inbox_shows_only_the_accounts_own_simulated_mail(self):
        client = self.client(self.app)
        self.start(client, "user")

        page = client.get("/demo/inbox").get_data(as_text=True)

        self.assertIn("[SIMULATED]", page)
        self.assertIn(f"To: {demo_data.REQUESTER}@example.com", page)
        self.assertNotIn(f"To: {demo_data.TECHNICIAN}@", page)

    def test_new_ticket_appears_in_the_inbox(self):
        client = self.client(self.app)
        self.start(client, "user")
        client.post("/tickets/new", data={
            "title": "Keyboard missing keys", "description": "The Q key.",
            "priority": "Low"})
        path = self.sandbox_of(client)
        ticket_id = self.query(path, "SELECT MAX(id) FROM tickets")[0][0]

        page = client.get("/demo/inbox").get_data(as_text=True)
        self.assertIn(f"Ticket #{ticket_id} created", page)

    def test_inbox_needs_a_signed_in_visitor(self):
        response = self.client(self.app).get("/demo/inbox")
        self.assertEqual(response.status_code, 302)


# ---------------------------------------------------
# THE FICTIONAL DATA
# ---------------------------------------------------

class DemoDataTests(DemoTestCase):

    def setUp(self):
        super().setUp()
        self.path = str(self.temp / "seed.sqlite3")
        migrations.migrate(self.path)
        self.now = datetime(2026, 6, 15, 9, 30, tzinfo=timezone.utc)
        self.accounts = demo_data.populate(self.path, self.now)

    def test_accounts(self):
        self.assertEqual(set(self.accounts),
                         {username for username, _r, _a in demo_data.ACCOUNTS})

        for username, email, active in self.query(
            self.path, "SELECT username, email, is_active FROM users"
        ):
            self.assertEqual(email, f"{username}@example.com")

        self.assertEqual(self.query(
            self.path, "SELECT username FROM users WHERE is_active = 0"),
            [("kim.contractor",)])

        # Nobody knows the password; it is not empty or a known value
        for (password_hash,) in self.query(self.path,
                                           "SELECT password_hash FROM users"):
            self.assertTrue(password_hash.startswith(("scrypt:", "pbkdf2:")))

    def test_tickets_cover_every_status_and_priority(self):
        statuses = {row[0] for row in self.query(
            self.path, "SELECT status FROM tickets")}
        priorities = {row[0] for row in self.query(
            self.path, "SELECT priority FROM tickets")}

        self.assertEqual(statuses, {"Open", "In Progress", "Resolved",
                                    "Closed"})
        self.assertEqual(priorities, {"Low", "Medium", "High", "Critical"})

    def test_sla_states_are_varied(self):
        token = database.use_sandbox(self.path)

        try:
            states = {
                database.get_ticket_sla_status(ticket_id, now=self.now)
                ["status"]
                for (ticket_id,) in self.query(self.path,
                                               "SELECT id FROM tickets")
            }
        finally:
            database.reset_sandbox(token)

        self.assertEqual(states, {"Within SLA", "Due Soon", "Overdue",
                                  "Met", "Breached"})

    def test_nothing_is_dated_after_now(self):
        latest = self.now.strftime("%Y-%m-%d %H:%M:%S")

        for table in ("tickets", "comments", "ticket_history",
                      "audit_events"):
            with self.subTest(table=table):
                (maximum,) = self.query(
                    self.path, f"SELECT MAX(created_at) FROM {table}")[0]
                self.assertLessEqual(maximum, latest)

    def test_rows_follow_the_application_rules(self):
        # Every ticket has its created event and SLA row
        self.assertEqual(self.query(
            self.path,
            "SELECT COUNT(*) FROM tickets t WHERE NOT EXISTS (SELECT 1 FROM "
            "ticket_history h WHERE h.ticket_id = t.id AND "
            "h.action = 'created') OR NOT EXISTS (SELECT 1 FROM ticket_sla "
            "s WHERE s.ticket_id = t.id)"), [(0,)])

        # Assignees are always staff, and notifications only use the
        # reviewed payload fields
        self.assertEqual(self.query(
            self.path,
            "SELECT COUNT(*) FROM tickets t JOIN users u ON "
            "u.username = t.assigned_to WHERE u.role NOT IN "
            "('technician', 'admin')"), [(0,)])
        self.assertTrue(self.query(self.path,
                                   "SELECT COUNT(*) FROM notifications")[0][0])

        self.assertEqual(
            self.query(self.path, "PRAGMA foreign_key_check"), [])
        self.assertEqual(
            self.query(self.path, "PRAGMA integrity_check"), [("ok",)])

    def test_only_fictional_addresses_and_documentation_ips(self):
        for (address,) in self.query(
            self.path, "SELECT source_address FROM audit_events "
                       "WHERE source_address IS NOT NULL"
        ):
            self.assertRegex(address, r"^(203\.0\.113|198\.51\.100)\.")

        text = " ".join(
            str(value)
            for table in ("tickets", "comments")
            for row in self.query(self.path, f"SELECT * FROM {table}")
            for value in row
        )
        self.assertIsNone(re.search(r"[\w.+-]+@(?!example\.com)[\w-]+\.",
                                    text))


if __name__ == "__main__":
    unittest.main()
