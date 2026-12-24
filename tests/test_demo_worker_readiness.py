"""Run parts of the demo server scripts, with no service manager or network."""

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


class DemoWorkerReadinessTests(unittest.TestCase):
    def test_update_waits_for_current_worker(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "deploy/demo/update-demo-server.sh").read_text(encoding="utf-8")
        functions = source[source.index("worker_ready() {"):source.index("switch_to() {")]
        script = """
set -euo pipefail
STAGING_HOST=helpdesk.example.org
systemctl() { echo 42; }
helpdesk-admin() { shift; "$TEST_PYTHON" "$@"; }
curl() { echo '{"status":"ready"}'; }
sleep() { return 1; }
""" + functions + "healthy"
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, HELPDESK_STATE_DIR=folder, TEST_PYTHON=sys.executable)
            path = Path(folder) / "notification-worker.json"
            for pid, state, expected in ((41, "running", 1), (42, "stopped", 1),
                                         (42, "running", 0), (42, "paused", 0)):
                with self.subTest(pid=pid, state=state):
                    path.write_text(json.dumps({"pid": pid, "state": state}), encoding="utf-8")
                    result = subprocess.run(["bash", "-c", script], cwd=root, env=env)
                    self.assertEqual(result.returncode, expected)


class DemoUpdateRollbackTests(unittest.TestCase):
    def test_a_failed_update_ends_with_the_old_release_serving(self):
        """Also when the new release changed the database, or could not."""

        source = (Path(__file__).resolve().parents[1]
                  / "deploy/demo/update-demo-server.sh").read_text(encoding="utf-8")
        script = """
set -euo pipefail
REL=new PREVIOUS=old RELEASE_TAG=v2.0.0
systemctl() { :; }
journalctl() { :; }
switch_to() { current=$1; }
sql() { "$TEST_PYTHON" -c 'import sqlite3, sys
print(*sqlite3.connect("live.db").execute(sys.argv[1]).fetchall())' "$1"; }
# The new release never starts; the old one refuses a newer database
healthy() { [[ $current == old && $(sql "PRAGMA user_version") == "(1,)" ]]; }
helpdesk-admin() {
    case "$*" in
        *" db-status") return 1 ;;
        *" init-db "*) $MIGRATES && cp live.db "${@: -1}" && sql "PRAGMA user_version = 2" ;;
        python*) shift; "$TEST_PYTHON" "$@" ;;
    esac
}
""" + source[source.index("# 2. A verified backup"):].replace(
            "/var/lib/helpdesk/helpdesk.db", "live.db").replace(
            "/var/backups/helpdesk/", "")

        for migrates in ("true", "false"):
            with self.subTest(migrates=migrates), tempfile.TemporaryDirectory() as folder:
                live = sqlite3.connect(Path(folder) / "live.db")
                live.execute("PRAGMA user_version = 1")
                live.close()

                result = subprocess.run(
                    ["bash", "-c", script], cwd=folder, capture_output=True, text=True,
                    env=dict(os.environ, TEST_PYTHON=sys.executable, MIGRATES=migrates))

                self.assertIn("the previous release is serving again", result.stderr)
                self.assertEqual(result.returncode, 1)


class DemoInstallTests(unittest.TestCase):
    def test_a_hostname_that_does_not_resolve_is_explained(self):
        source = (Path(__file__).resolve().parents[1]
                  / "deploy/demo/install-demo-server.sh").read_text(encoding="utf-8")
        script = """
set -euo pipefail
CI_MODE=0 STAGING_HOST=demo.example.org
die() { echo "$*" >&2; exit 1; }
getent() { return 2; }
ip() { echo "2: eth0 inet 203.0.113.5/24"; }
""" + source[source.index("if [[ $CI_MODE -eq 0 ]]; then\n    resolved="):
             source.index("# --- phase 1: base system")]

        result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)

        self.assertIn("demo.example.org resolves to 'nothing'", result.stderr)
        self.assertEqual(result.returncode, 1)
