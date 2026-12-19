"""Run only the demo readiness predicate, with no service manager or network."""

import json
import os
from pathlib import Path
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
