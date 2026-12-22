"""Verify a JIMI CI Bench from its root. Never select a site or fetch a branch here."""

import hashlib
import json
import os
import subprocess
import sys
from importlib import import_module, metadata
from pathlib import Path

ERP = "moonkerlo/erpnext-jimi"
FRAPPE = "frappe/frappe"
APPS = Path("apps")
LOCK = APPS / "erpnext/doc/release-lock.json"
RECORD = Path("evidence/build.json")


def require(condition, message):
	if not condition:
		raise SystemExit(message)


def git(app, *args):
	return subprocess.check_output(["git", "-C", APPS / app, *args], text=True).strip()


def read_lock():
	lock = json.loads(LOCK.read_text())
	policy = lock["preflight_policy"]
	require(type(lock["schema_version"]) is int and lock["schema_version"] == 1, "Unsupported lock schema")
	require(policy["require_matching_commit_and_build_digest"] is True, "Build verification required")
	require(policy["legacy_compose_certified"] is False, "Legacy Compose is not a CI source")
	require(policy["live_upgrade_authorized"] is False, "This workflow cannot authorize a live upgrade")
	pins = lock["runtime_baseline"]
	# An edit to the candidate's JSON alone must not authorize a different baseline.
	for app, repo, commit in (
		("erpnext", ERP, "fa53108119b950c810d33eedb9190e231469e701"),
		("frappe", FRAPPE, "3a3434b95006c233d69641258436151c1b7a244c"),
	):
		pin = pins[app]
		require(pin["repository"] == f"https://github.com/{repo}", f"Wrong {app} repository")
		require(pin["commit"] == commit and pin["version"] == "16.62.0", f"Unapproved {app} baseline")
	require(pins["erpnext"]["branch"] == "version-16", "Wrong fork branch")
	return pins


def verify_checkout(app, pin):
	origin = git(app, "remote", "get-url", "origin").removesuffix(".git")
	require(
		origin.replace("git@github.com:", "https://github.com/") == pin["repository"], f"Wrong {app} origin"
	)
	head = git(app, "rev-parse", "HEAD")
	if app == "erpnext":
		require(os.environ["GITHUB_REPOSITORY"] == ERP, "Not the JIMI fork")
		require(head == os.environ["GITHUB_SHA"], "ERPNext checkout is not the event candidate")
		git(app, "merge-base", "--is-ancestor", pin["commit"], head)
	else:
		require(head == pin["commit"], "Frappe commit mismatch")
	git(app, "diff", "--quiet", "HEAD", "--")
	return head


def verify_installation(app, pin):
	module = import_module(app)
	path = APPS / app / app / "__init__.py"
	require(path.samefile(module.__file__), f"{app} imported from outside the verified checkout")
	require(module.__version__ == metadata.version(app) == pin["version"], f"Wrong {app} version")


def verify_site(installed):
	site = os.environ["JIMI_TEST_SITE"]
	require(site == "test_jimi.localhost", "Not the disposable CI site")
	require(installed == {site: ["frappe", "erpnext"]}, "Unexpected site or installed apps")


def assets_digest():
	root = Path("sites/assets")
	files = {root / "assets.json", root / "assets-rtl.json"}
	for manifest in sorted(files):
		entries = json.loads(manifest.read_text())
		require(entries, f"Empty manifest: {manifest}")
		if manifest.name == "assets.json":
			require({"desk.bundle.js", "erpnext.bundle.js"} <= entries.keys(), "Missing app bundles")
		for url in entries.values():
			require(url.startswith("/assets/") and ".." not in Path(url).parts, "Invalid asset path")
			files.add(Path("sites") / url.lstrip("/"))
	for folder in ("frappe/dist", "frappe/studio", "erpnext/dist", "erpnext/banking"):
		outputs = [path for path in (root / folder).rglob("*") if path.is_file()]
		require(outputs, f"Missing build output: {folder}")
		files.update(outputs)
	files.add(APPS / "erpnext/erpnext/www/banking.html")
	digest = hashlib.sha256()
	for path in sorted(files):
		with path.open("rb") as stream:
			digest.update(str(path).encode() + b"\0" + hashlib.file_digest(stream, "sha256").digest())
	return digest.hexdigest()


def build_record(pins, candidate):
	framework = verify_checkout("frappe", pins["frappe"])
	for app in ("frappe", "erpnext"):
		verify_installation(app, pins[app])
	packages = sorted((dist.name, dist.version) for dist in metadata.distributions())
	record = {
		"erpnext_base": pins["erpnext"]["commit"],
		"erpnext_commit": candidate,
		"erpnext_version": pins["erpnext"]["version"],
		"frappe_commit": framework,
		"frappe_version": pins["frappe"]["version"],
		"python": sys.version.split()[0],
		"python_packages_sha256": hashlib.sha256(json.dumps(packages).encode()).hexdigest(),
		"assets_sha256": assets_digest(),
	}
	record["build_sha256"] = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
	return record


def main(action):
	pins = read_lock()
	candidate = verify_checkout("erpnext", pins["erpnext"])
	if action == "resolve":
		print(pins["frappe"]["commit"])
		return
	if action == "sources":
		verify_checkout("frappe", pins["frappe"])
		return
	if action == "installed":
		installed = json.load(sys.stdin)
		verify_site(installed)
		Path("evidence/installed.json").write_text(json.dumps(installed, indent=2))
		return
	record = build_record(pins, candidate)
	if action == "record":
		with RECORD.open("x") as stream:
			json.dump(record, stream, indent=2)
	elif action == "verify":
		require(record == json.loads(RECORD.read_text()), "Build changed after the initial snapshot")
	else:
		raise SystemExit("Expected resolve, sources, installed, record or verify")
	print(json.dumps(record, indent=2))


if __name__ == "__main__":
	main(sys.argv[1])
