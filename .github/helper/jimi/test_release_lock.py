"""Offline checks for the gate. No Frappe imports, network or site required."""

import json
import os
import subprocess
import unittest
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import block1
import release_lock as lock

FORK = Path(__file__).resolve().parents[3]


class TestLock(unittest.TestCase):
	def setUp(self):
		self.enterContext(chdir(self.enterContext(TemporaryDirectory())))
		lock.LOCK.parent.mkdir(parents=True)
		lock.LOCK.write_bytes((FORK / "doc/release-lock.json").read_bytes())
		self.pins = lock.read_lock()

	def test_rejects_changed_pins_and_policy(self):
		for section, key, value in (
			("erpnext", "repository", "https://github.com/frappe/erpnext"),
			("erpnext", "branch", "develop"),
			("erpnext", "commit", "0" * 40),
			("frappe", "commit", "version-16"),
			("frappe", "version", "16.62.1"),
			("policy", "require_matching_commit_and_build_digest", False),
			("policy", "live_upgrade_authorized", True),
			("policy", "legacy_compose_certified", True),
		):
			with self.subTest(key=key, value=value):
				data = json.loads((FORK / "doc/release-lock.json").read_text())
				target = (
					data["preflight_policy"] if section == "policy" else data["runtime_baseline"][section]
				)
				target[key] = value
				lock.LOCK.write_text(json.dumps(data))
				with self.assertRaises(SystemExit):
					lock.read_lock()

	@patch.dict(os.environ, GITHUB_REPOSITORY=lock.ERP, GITHUB_SHA="1" * 40)
	def test_event_sha_and_ancestry_are_both_required(self):
		pin = self.pins["erpnext"]
		with (
			patch.object(lock, "git", side_effect=[pin["repository"], pin["commit"]]),
			self.assertRaisesRegex(SystemExit, "event candidate"),
		):
			lock.verify_checkout("erpnext", pin)
		failure = subprocess.CalledProcessError(1, "merge-base")
		with patch.object(lock, "git", side_effect=[pin["repository"], "1" * 40, failure]) as git:
			with self.assertRaises(subprocess.CalledProcessError):
				lock.verify_checkout("erpnext", pin)
			git.assert_called_with("erpnext", "merge-base", "--is-ancestor", pin["commit"], "1" * 40)

	def test_wrong_framework_head(self):
		pin = self.pins["frappe"]
		with (
			patch.object(lock, "git", side_effect=[pin["repository"], "0" * 40]),
			self.assertRaisesRegex(SystemExit, "Frappe commit"),
		):
			lock.verify_checkout("frappe", pin)

	def test_asset_bytes_not_just_names_are_checked(self):
		root = Path("sites/assets")
		for folder in ("frappe/dist", "frappe/studio", "erpnext/dist", "erpnext/banking"):
			(root / folder).mkdir(parents=True)
			(root / folder / "app.js").write_text("original")
		entry = Path("apps/erpnext/erpnext/www/banking.html")
		entry.parent.mkdir(parents=True)
		entry.write_text("banking")
		entries = {
			"desk.bundle.js": "/assets/frappe/dist/app.js",
			"erpnext.bundle.js": "/assets/erpnext/dist/app.js",
		}
		for name in ("assets.json", "assets-rtl.json"):
			(root / name).write_text(json.dumps(entries))
		before = lock.assets_digest()
		(root / "erpnext/dist/app.js").write_text("changed")
		self.assertNotEqual(before, lock.assets_digest())

	@patch.dict(os.environ, JIMI_TEST_SITE="test_jimi.localhost", CI="true")
	def test_disposable_site_and_exact_apps(self):
		site = os.environ["JIMI_TEST_SITE"]
		lock.verify_site({site: ["frappe", "erpnext"]})
		with self.assertRaises(SystemExit):
			lock.verify_site({site: ["frappe"]})
		os.environ["JIMI_TEST_SITE"] = "other-site"
		with self.assertRaises(SystemExit):
			block1.main()

	def test_only_complete_successful_suites_pass(self):
		self.assertEqual(len(block1.MODULES), 7)
		self.assertEqual(sum(block1.MODULES.values()), 55)
		output = "Ran 4 tests in 1.0s\n\nOK\n"
		self.assertTrue(block1.result(output, 0, 4)["passed"])
		self.assertFalse(block1.result(output, 1, 4)["passed"])
		for summary in (
			"",
			output * 2,
			output.replace("4", "0"),
			output.replace("4", "3"),
			output.replace("OK", "OK (skipped=1)"),
			output.replace("OK", "FAILED (errors=1)"),
		):
			with self.subTest(summary=summary):
				self.assertFalse(block1.result(summary, 0, 4)["passed"])


if __name__ == "__main__":
	unittest.main()
