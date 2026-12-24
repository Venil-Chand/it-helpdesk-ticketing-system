"""
The public demonstration mode. Off unless HELPDESK_DEMO_MODE=1.

    HELPDESK_DEMO_MODE           1 turns the demo on; 0 or unset leaves it off
    HELPDESK_DEMO_DIR            absolute folder for the visitors' private
                                 copies (required in demo mode)
    HELPDESK_DEMO_TTL_MINUTES    how long one private copy lives
                                 (default 60, from 5 to 240)
    HELPDESK_DEMO_MAX_SANDBOXES  how many copies may exist at once
                                 (default 100, from 1 to 1000)
    HELPDESK_DEMO_SOURCE_URL     https link shown as "Get the source code"

A real installation never sets these and is not affected: create_app()
registers nothing from this module unless HELPDESK_DEMO_MODE=1.

How the demo works
------------------
* A visitor picks a role under "Explore the demo" on the sign-in page.
  POST /demo/start creates a private copy of the fictional demo data
  (helpdesk/demo_data.py) for that visitor alone, signs the visitor in as
  the matching fictional account and keeps the copy's name in the signed
  session cookie.
* For every request of that visitor, database.get_db() is pointed at the
  copy (database.use_sandbox), so whatever the visitor does - new tickets,
  comments, assignments, status changes - happens in the copy and nobody
  else ever sees it. The database at HELPDESK_DATABASE_PATH holds no
  visitor data.
* A copy is deleted when the visitor logs out, and in any case
  HELPDESK_DEMO_TTL_MINUTES after it was made: "flask demo-sweep" (run by
  a timer) and every new start remove expired copies, and an expired copy
  is never opened again.
* Each copy is capped at about 10 MB (database.SANDBOX_MAX_PAGES), at most
  HELPDESK_DEMO_MAX_SANDBOXES exist at once, and starting a demo and every
  ticket change are rate limited per client address (DEMO_ROUTE_LIMITS).

What a visitor can never do, whatever role they chose
-----------------------------------------------------
* Sign in with a password: the fictional accounts have random, unknown
  passwords, and password sign-in is turned off.
* Change a password, create accounts, change roles, deactivate or
  reactivate accounts, or reset passwords. The administrator role can open
  the account and audit pages, but every change there is refused.
* Send email: demo mode refuses NOTIFICATION_DELIVERY=smtp. Notifications
  are only queued inside the visitor's copy and shown on a simulated inbox
  page, addressed to the fictional account that would receive them.
* Every role and ownership check of the real application still applies
  inside the copy: the demo adds restrictions and never removes one.
"""

import functools
import os
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import click
from flask.cli import with_appcontext
from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import database as db
import migrations
import security_config
from notifications import render as notification_render
from notifications import settings as notification_settings

from . import clock, demo_data
from .auth import login_required, session_has_identity

MODE_VARIABLE = "HELPDESK_DEMO_MODE"
DIR_VARIABLE = "HELPDESK_DEMO_DIR"
TTL_VARIABLE = "HELPDESK_DEMO_TTL_MINUTES"
MAX_VARIABLE = "HELPDESK_DEMO_MAX_SANDBOXES"
SOURCE_URL_VARIABLE = "HELPDESK_DEMO_SOURCE_URL"

DEFAULT_TTL_MINUTES = 60
TTL_MINUTES_RANGE = (5, 240)
DEFAULT_MAX_SANDBOXES = 100
MAX_SANDBOXES_RANGE = (1, 1000)
DEFAULT_SOURCE_URL = (
    "https://github.com/Venil-Chand/it-helpdesk-ticketing-system"
)

_SOURCE_URL = re.compile(r"https://[A-Za-z0-9.-]+(?:/[A-Za-z0-9._~/-]*)?",
                         re.ASCII)

# The application's code folder; the demo folder must be outside it
PROJECT_ROOT = Path(__file__).resolve().parent.parent

SETTINGS_KEY = "helpdesk.demo_settings"

# Session value naming the visitor's private copy
SESSION_KEY = "demo_sandbox"

# Role chosen on the sign-in page -> fictional account the visitor uses
ROLE_ACCOUNTS = {
    "admin": demo_data.ADMIN,
    "technician": demo_data.TECHNICIAN,
    "user": demo_data.REQUESTER,
}

ROLE_LABELS = {
    "admin": "Administrator",
    "technician": "Technician",
    "user": "Employee",
}

# Copy names: creation time in Unix seconds, then 128 random bits. The
# name is the only thing kept in the cookie, and it can only ever match a
# file inside the demo folder.
_SANDBOX_NAME = re.compile(r"([0-9]{10})-([0-9a-f]{32})", re.ASCII)
SANDBOX_SUFFIX = ".sqlite3"
CREATING_SUFFIX = ".creating"
JOURNAL_SUFFIX = SANDBOX_SUFFIX + "-journal"

# A half-made copy older than this was left by a crashed start
STALE_CREATING_SECONDS = 300

# A name dated further in the future than this is not trusted
CLOCK_SKEW_SECONDS = 300

# Extra per-address limits on POST requests while the demo is on
DEMO_ROUTE_LIMITS = {
    "demo.start": "5 per minute;30 per hour",
    "tickets.new_ticket": "10 per minute;60 per hour",
    "tickets.add_comment": "20 per minute;120 per hour",
    "tickets.update_ticket": "30 per minute;200 per hour",
}

ACCOUNT_CHANGES_OFF = (
    "Account changes are turned off in the public demo. Install your own "
    "copy to try account administration."
)

# POST requests refused in demo mode whatever the role:
# endpoint -> (message, where the visitor is sent back to)
BLOCKED_POSTS = {
    "auth.login": (
        "Password sign-in is turned off on the public demo. Choose a role "
        "under \"Explore the demo\" instead.",
        "auth.login",
    ),
    "account.change_password": (
        "Passwords cannot be changed in the public demo.",
        "account.change_password",
    ),
    "admin.new_user": (ACCOUNT_CHANGES_OFF, "admin.users"),
    "admin.change_role": (ACCOUNT_CHANGES_OFF, "admin.users"),
    "admin.set_active": (ACCOUNT_CHANGES_OFF, "admin.users"),
    "admin.reset_password": (ACCOUNT_CHANGES_OFF, "admin.users"),
}

# Requests that never open a private copy: no account, no ticket data
UNSANDBOXED_ENDPOINTS = frozenset({"static", "health.healthz",
                                   "health.readyz"})

# Requests that need no redirect when an old copy has expired
START_ENDPOINTS = frozenset({"auth.login", "demo.start"})

# The simulated inbox shows at most this many messages
INBOX_LIMIT = 50

# Shown as the sender of simulated notifications; never a real domain
DEMO_SENDER = "helpdesk@demo.invalid"

bp = Blueprint("demo", __name__, url_prefix="/demo")


# ---------------------------------------------------
# SETTINGS
# ---------------------------------------------------

@dataclass(frozen=True)
class DemoSettings:
    directory: Path
    ttl: timedelta
    max_sandboxes: int
    source_url: str

    @property
    def ttl_seconds(self):
        return int(self.ttl.total_seconds())

    @property
    def ttl_minutes(self):
        return self.ttl_seconds // 60


def _whole_number(environ, name, default, allowed, problems):
    text = environ.get(name, "").strip()

    if not text:
        return default

    low, high = allowed

    if not (text.isascii() and text.isdigit()) or not (
        low <= int(text) <= high
    ):
        problems.append(f"{name} must be a whole number from {low} to "
                        f"{high}.")
        return default

    return int(text)


def load_demo_settings(environ):
    """
    Return DemoSettings if the demo is turned on, None if it is off.

    Raises security_config.ConfigurationError, naming variables only, if
    the demo settings are unusable or unsafe.
    """

    mode = environ.get(MODE_VARIABLE, "").strip()

    if mode in ("", "0"):
        return None

    if mode != "1":
        raise security_config.ConfigurationError(
            f"{MODE_VARIABLE} must be 1 (demo on) or 0 / unset (demo off)."
        )

    problems = []
    directory = None
    raw_directory = environ.get(DIR_VARIABLE, "").strip()

    if not raw_directory:
        problems.append(f"{DIR_VARIABLE} is required when {MODE_VARIABLE}=1.")
    elif not os.path.isabs(raw_directory):
        problems.append(f"{DIR_VARIABLE} must be an absolute path.")
    else:
        directory = Path(os.path.normpath(raw_directory))

        if directory == PROJECT_ROOT or PROJECT_ROOT in directory.parents:
            problems.append(
                f"{DIR_VARIABLE} must be outside the application's code "
                "folder."
            )
        elif directory.exists() and not directory.is_dir():
            problems.append(f"{DIR_VARIABLE} must name a folder.")

    ttl_minutes = _whole_number(environ, TTL_VARIABLE, DEFAULT_TTL_MINUTES,
                                TTL_MINUTES_RANGE, problems)
    max_sandboxes = _whole_number(environ, MAX_VARIABLE,
                                  DEFAULT_MAX_SANDBOXES,
                                  MAX_SANDBOXES_RANGE, problems)

    source_url = (environ.get(SOURCE_URL_VARIABLE, "").strip()
                  or DEFAULT_SOURCE_URL)

    if not _SOURCE_URL.fullmatch(source_url):
        problems.append(f"{SOURCE_URL_VARIABLE} must be a plain https:// "
                        "link.")

    # The demo is public: whatever a visitor does must never reach a real
    # mailbox, so only simulated delivery is accepted
    delivery = environ.get("NOTIFICATION_DELIVERY", "").strip().lower()

    if delivery not in ("", notification_settings.LOCAL):
        problems.append(
            "The public demo never sends email: set "
            "NOTIFICATION_DELIVERY=local or leave it unset."
        )

    if problems:
        raise security_config.ConfigurationError(
            "Unsafe demo configuration:\n  - " + "\n  - ".join(problems)
        )

    return DemoSettings(
        directory=directory,
        ttl=timedelta(minutes=ttl_minutes),
        max_sandboxes=max_sandboxes,
        source_url=source_url,
    )


def get_demo_settings(app):
    """The DemoSettings of an application with the demo on, else None."""

    return app.extensions.get(SETTINGS_KEY)


# ---------------------------------------------------
# PRIVATE COPIES ("SANDBOXES")
# ---------------------------------------------------

@dataclass(frozen=True)
class Sandbox:
    name: str
    path: Path
    created_at: int

    def expires_at(self, settings):
        return self.created_at + settings.ttl_seconds

    def is_expired(self, settings, now):
        return (
            now >= self.expires_at(settings)
            or self.created_at > now + CLOCK_SKEW_SECONDS
        )


def sandbox_for(settings, name):
    """The Sandbox a (possibly forged) name refers to, or None."""

    if not isinstance(name, str):
        return None

    match = _SANDBOX_NAME.fullmatch(name)

    if match is None:
        return None

    return Sandbox(
        name=name,
        path=settings.directory / (name + SANDBOX_SUFFIX),
        created_at=int(match.group(1)),
    )


def _remove(path):
    try:
        os.unlink(path)
        return True
    except FileNotFoundError:
        return False


def remove_sandbox(sandbox):
    """Delete a private copy and any journal SQLite left beside it."""

    removed = _remove(sandbox.path)
    _remove(str(sandbox.path) + "-journal")
    return removed


def _entries(settings):
    try:
        return list(os.scandir(settings.directory))
    except FileNotFoundError:
        return []


def count_sandboxes(settings, now):
    """Copies that exist and have not expired, including ones being made."""

    count = 0

    for entry in _entries(settings):
        for suffix in (SANDBOX_SUFFIX, CREATING_SUFFIX):
            if entry.name.endswith(suffix):
                sandbox = sandbox_for(settings, entry.name[:-len(suffix)])

                if sandbox is not None and not sandbox.is_expired(settings,
                                                                  now):
                    count += 1

    return count


def sweep(settings, now):
    """
    Delete expired copies and leftovers of interrupted starts.

    Only files whose names this module could have made are touched.
    Returns the number of copies deleted.
    """

    removed = 0

    for entry in _entries(settings):
        name = entry.name

        if name.endswith(SANDBOX_SUFFIX):
            sandbox = sandbox_for(settings, name[:-len(SANDBOX_SUFFIX)])

            if sandbox is not None and sandbox.is_expired(settings, now):
                removed += remove_sandbox(sandbox)

        elif name.endswith((CREATING_SUFFIX, CREATING_SUFFIX + "-journal",
                            JOURNAL_SUFFIX)):
            stem = name.split(".", 1)[0]
            match = _SANDBOX_NAME.fullmatch(stem)
            copy = settings.directory / (stem + SANDBOX_SUFFIX)

            if (
                match is not None
                and now - int(match.group(1)) > STALE_CREATING_SECONDS
                and not (name.endswith(JOURNAL_SUFFIX) and copy.exists())
            ):
                _remove(entry.path)

    return removed


def create_sandbox(settings, now):
    """
    Make a new private copy of the demo data.

    The copy is built under a temporary name and renamed when complete,
    so a half-made copy is never opened. Returns (Sandbox, accounts),
    where accounts maps each fictional username to its id and session
    version. Raises OSError, sqlite3.Error or migrations.MigrationError.
    """

    settings.directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    name = f"{now:010d}-{secrets.token_hex(16)}"
    sandbox = sandbox_for(settings, name)
    temporary = settings.directory / (name + CREATING_SUFFIX)

    # O_EXCL: never reuse or follow an existing file; 0600: owner only
    os.close(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                     0o600))

    try:
        migrations.migrate(str(temporary))
        accounts = demo_data.populate(
            str(temporary), datetime.fromtimestamp(now, timezone.utc)
        )
        os.replace(temporary, sandbox.path)

    except BaseException:
        _remove(temporary)
        _remove(str(temporary) + "-journal")
        raise

    return sandbox, accounts


# ---------------------------------------------------
# REQUEST HOOKS
# ---------------------------------------------------

def _activate_sandbox():
    """
    Point this request's database connections at the visitor's copy.

    Registered before auth.load_current_user, so the signed-in account is
    read from the copy. A visitor whose copy has expired or disappeared is
    signed out; a signed-in session without a copy (impossible unless the
    demo was switched on over an existing database) is discarded.
    """

    settings = get_demo_settings(current_app)
    path = None
    response = None

    if request.endpoint not in UNSANDBOXED_ENDPOINTS:
        name = session.get(SESSION_KEY)

        if name is not None:
            sandbox = sandbox_for(settings, name)
            now = clock.current_time()

            if (
                sandbox is not None
                and not sandbox.is_expired(settings, now)
                and sandbox.path.is_file()
            ):
                path = str(sandbox.path)
                g.demo_sandbox = sandbox

            else:
                session.clear()

                if sandbox is not None:
                    remove_sandbox(sandbox)

                if request.endpoint not in START_ENDPOINTS:
                    flash(
                        "Your demo session has ended and its private data "
                        "was deleted. Choose a role to start again.",
                        "info"
                    )
                    response = redirect(url_for("auth.login"))

        elif session_has_identity():
            session.clear()

    g.demo_token = db.use_sandbox(path)
    return response


def _deactivate_sandbox(_error=None):
    token = g.pop("demo_token", None)

    if token is not None:
        db.reset_sandbox(token)


def _template_context():
    settings = get_demo_settings(current_app)

    info = {
        "source_url": settings.source_url,
        "ttl_minutes": settings.ttl_minutes,
        "roles": ROLE_LABELS,
        "expires_at": None,
        "minutes_left": None,
    }

    sandbox = g.get("demo_sandbox")

    if sandbox is not None:
        expires = sandbox.expires_at(settings)
        info["expires_at"] = datetime.fromtimestamp(expires, timezone.utc)
        info["minutes_left"] = max(
            0, (expires - clock.current_time() + 59) // 60
        )

    return {"demo": info}


def register(app, settings):
    """
    Turn the demo on for `app`. create_app() calls this before it adds
    auth.load_current_user, so the account is read from the right copy.
    """

    app.extensions[SETTINGS_KEY] = settings
    app.before_request(_activate_sandbox)
    app.teardown_request(_deactivate_sandbox)
    app.context_processor(_template_context)


def _refuse_post(view, message, endpoint):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if request.method == "POST":
            flash(message, "warning")
            return redirect(url_for(endpoint))

        return view(*args, **kwargs)

    return wrapped


def demo_logout():
    """
    Leave the demo: sign out and delete the private copy at once.

    Replaces auth.logout in demo mode. CSRF protection still applies,
    because it runs before every POST view.
    """

    sandbox = g.get("demo_sandbox")
    session.clear()

    if sandbox is not None:
        remove_sandbox(sandbox)
        flash("You have left the demo. Your private copy of the demo data "
              "was deleted.", "info")
    else:
        flash("You have been logged out.", "info")

    return redirect(url_for("auth.login"))


def apply_restrictions(app):
    """Refuse the account-changing requests; called after the blueprints."""

    for endpoint, (message, target) in BLOCKED_POSTS.items():
        app.view_functions[endpoint] = _refuse_post(
            app.view_functions[endpoint], message, target
        )

    app.view_functions["auth.logout"] = demo_logout


# ---------------------------------------------------
# ROUTES
# ---------------------------------------------------

def _start_failed(message, category="warning"):
    flash(message, category)
    return render_template("login.html"), 503


@bp.route("/start", methods=["POST"])
def start():
    """Create a private copy and sign the visitor in with the chosen role."""

    settings = get_demo_settings(current_app)
    role = request.form.get("role", "")

    if role not in ROLE_ACCOUNTS:
        flash("Choose one of the demo roles.", "danger")
        return redirect(url_for("auth.login"))

    now = clock.current_time()

    # A visitor starting again does not need the old copy any more
    previous = g.get("demo_sandbox")

    if previous is not None:
        remove_sandbox(previous)
        g.demo_sandbox = None

    sweep(settings, now)

    if count_sandboxes(settings, now) >= settings.max_sandboxes:
        current_app.logger.warning(
            "Demo refused a start: %d private copies already exist",
            settings.max_sandboxes
        )
        return _start_failed("The demo is busy right now. Please try again "
                             "in a few minutes.")

    try:
        sandbox, accounts = create_sandbox(settings, now)

    except (OSError, sqlite3.Error, migrations.MigrationError) as error:
        current_app.logger.error("Could not create a demo copy: %s",
                                 type(error).__name__)
        return _start_failed("The demo could not be started. Please try "
                             "again shortly.", "danger")

    username = ROLE_ACCOUNTS[role]
    account = accounts[username]

    session.clear()
    session.permanent = True
    session["user_id"] = account["id"]
    session["session_version"] = account["session_version"]
    session["issued_at"] = now
    session[SESSION_KEY] = sandbox.name

    current_app.logger.info("Demo started with the %s role", role)

    flash(
        f"Welcome! You are exploring as {username} ({ROLE_LABELS[role]}). "
        "Everything here is fictional and private to you, and it is "
        f"deleted after {settings.ttl_minutes} minutes or when you log out.",
        "success"
    )

    return redirect(url_for("dashboard.index"))


@bp.route("/inbox")
@login_required
def inbox():
    """
    The notifications the signed-in fictional account would have been
    emailed. Built by the same code that writes real messages, marked
    SIMULATED, and never sent anywhere.
    """

    conn = db.get_db()

    try:
        rows = conn.execute(
            """
            SELECT * FROM notifications
            WHERE recipient_user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (g.user.id, INBOX_LIMIT)
        ).fetchall()

        account = conn.execute(
            "SELECT email FROM users WHERE id = ?", (g.user.id,)
        ).fetchone()

    finally:
        conn.close()

    address = (account["email"] if account and account["email"]
               else f"{g.user.username}@{demo_data.EMAIL_DOMAIN}")

    delivery = notification_settings.DeliverySettings(
        mode=notification_settings.LOCAL, sender=DEMO_SENDER
    )

    messages = []

    for row in rows:
        try:
            message = notification_render.build_message(
                row, to_address=address, settings=delivery, simulated=True
            )
        except (KeyError, ValueError):
            continue

        messages.append({
            "subject": message["Subject"],
            "to": message["To"],
            "queued_at": row["created_at"],
            "ticket_id": row["ticket_id"],
            "body": message.get_content().strip(),
        })

    return render_template("demo_inbox.html", messages=messages)


# ---------------------------------------------------
# COMMAND LINE
# ---------------------------------------------------

@click.command("demo-sweep")
@with_appcontext
def demo_sweep_command():
    """Delete expired public-demo copies (run by a timer)."""

    settings = get_demo_settings(current_app)
    now = clock.current_time()
    removed = sweep(settings, now)

    click.echo(f"Removed {removed} expired demo copies; "
               f"{count_sandboxes(settings, now)} active "
               f"(limit {settings.max_sandboxes}).")


def register_commands(app):
    app.cli.add_command(demo_sweep_command)
