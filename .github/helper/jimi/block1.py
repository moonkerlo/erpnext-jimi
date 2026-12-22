"""Run only the seven R1A baseline modules on the runner's disposable site."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

# Minimum counts at the approved baseline. A narrower discovery must not turn CI green.
MODULES = {
	"erpnext.stock.doctype.color_specification.test_color_specification": 4,
	"erpnext.stock.doctype.item_attribute.test_item_attribute_color_mapping": 10,
	"erpnext.stock.doctype.item.test_item_color_specification": 6,
	"erpnext.manufacturing.marker_manufacturing.test_item_rules": 15,
	"erpnext.manufacturing.marker_manufacturing.test_inventory_setup": 7,
	"erpnext.manufacturing.marker_manufacturing.security.test_jimi_security": 8,
	"erpnext.manufacturing.marker_manufacturing.inventory.test_inventory_api": 5,
}


def result(output, code, minimum):
	# Frappe's light runner ignores --junit-xml-output and accepts zero tests.
	summaries = re.findall(r"^Ran (\d+) tests? in [^\n]+\n\n((?:OK|FAILED).*)$", output, re.MULTILINE)
	count, status = summaries[0] if len(summaries) == 1 else ("0", "")
	stats = dict(re.findall(r"(\w+)=(\d+)", status))
	return {
		"exit": code,
		"tests": int(count),
		"minimum": minimum,
		"errors": int(stats.get("errors", 0)),
		"failures": int(stats.get("failures", 0)),
		"skipped": int(stats.get("skipped", 0)),
		"passed": code == 0 and int(count) >= minimum and status == "OK",
	}


def main():
	site = os.environ["JIMI_TEST_SITE"]
	if site != "test_jimi.localhost" or os.environ.get("CI") != "true":
		raise SystemExit("Only the disposable CI site is allowed")
	results = {}
	for module, minimum in MODULES.items():
		print(f"::group::{module}", flush=True)
		process = subprocess.run(
			[
				sys.executable,
				"-m",
				"frappe.utils.bench_helper",
				"frappe",
				"--site",
				site,
				"run-tests",
				"--lightmode",
				"--module",
				module,
			],
			cwd="sites",
			stdout=subprocess.PIPE,
			stderr=subprocess.STDOUT,
			text=True,
		)
		print(process.stdout, "::endgroup::", sep="\n")
		results[module] = result(process.stdout, process.returncode, minimum)
		Path("evidence/block1.json").write_text(json.dumps(results, indent=2))
		if not results[module]["passed"]:
			print(f"::error::{module}: {results[module]}")
	if not all(entry["passed"] for entry in results.values()):
		raise SystemExit("Block 1 failed, skipped tests or did not run")


if __name__ == "__main__":
	main()
