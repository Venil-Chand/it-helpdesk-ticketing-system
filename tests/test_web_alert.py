"""Check the example failure wiring without starting system services."""

from configparser import ConfigParser
from pathlib import Path
import unittest


class WebAlertTests(unittest.TestCase):
    def test_web_failure_uses_existing_alert_template(self):
        units = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
        config = ConfigParser(interpolation=None, strict=False)
        config.read(units / "helpdesk-web.service", encoding="utf-8")
        self.assertEqual(config["Unit"]["OnFailure"], "helpdesk-alert@%n.service")
        self.assertEqual(config["Service"]["Restart"], "on-failure")
        self.assertTrue((units / "helpdesk-alert@.service").is_file())
