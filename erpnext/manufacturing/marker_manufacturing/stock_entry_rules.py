# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Server-side Stock Entry guard for managed Marker Set manufacture (step 05).

A valid BOM alone does not guarantee correct packing: the actual consumption
of a linked Manufacture Stock Entry is compared against the immediate BOM
composition scaled by this entry's good output quantity. Wrong-color,
substituted, missing or extra consumed items — including raw components —
are rejected before any ledger movement. Partial manufacture is supported as
long as each entry matches its own output; transfers, cancellations and
ordinary stock movements keep their standard behavior.
"""

import frappe
from frappe import _
from frappe.utils import flt

_MANAGED_PURPOSES = ("Manufacture", "Repack", "Material Consumption for Manufacture")
_SUPPORTED_SET_PURPOSES = ("Material Transfer for Manufacture", "Manufacture")
_TOLERANCE = 0.000001


def validate_stock_entry_rules(doc):
	"""Guard managed marker-set manufacture flows without touching anything else."""
	if doc.purpose not in _MANAGED_PURPOSES:
		# Standard transfers, deliveries, adjustments etc. remain untouched.
		return

	set_rows = [row.item_code for row in doc.items if _is_marker_set_item(row.item_code)]
	if not set_rows and not doc.work_order:
		return

	if doc.work_order:
		production_item = frappe.db.get_value("Work Order", doc.work_order, "production_item")
		role = frappe.db.get_value(
			"Item", production_item, "custom_manufacturing_role", cache=True
		)
		if role != "Marker Set":
			if set_rows:
				frappe.throw(
					_("A Marker Set Item may not appear in the manufacture of {0}.").format(
						frappe.bold(production_item)
					),
					title=_("Unexpected Marker Set Item"),
				)
			return

		if doc.purpose != "Manufacture":
			frappe.throw(
				_(
					"Managed Marker Set production supports only the standard transfer-to-WIP and linked Manufacture path; {0} is not allowed for set Work Order {1}."
				).format(frappe.bold(doc.purpose), frappe.bold(doc.work_order)),
				title=_("Unsupported Set Manufacture Path"),
			)

		_validate_set_manufacture(doc, doc.work_order, production_item)
		return

	# No Work Order linked: unsupported unlinked set production flows.
	frappe.throw(
		_(
			"Managed Marker Set manufacture requires a linked Work Order; unlinked {0} entries producing {1} are rejected."
		).format(frappe.bold(doc.purpose), frappe.bold(", ".join(sorted(set(set_rows)))),),
		title=_("Unlinked Marker Set Manufacture"),
	)


def _validate_set_manufacture(doc, work_order_name, production_item):
	finished_rows = [row for row in doc.items if row.is_finished_item]
	if len(finished_rows) != 1:
		frappe.throw(
			_("Set manufacture must contain exactly one finished item row."),
			title=_("Invalid Set Manufacture Entry"),
		)

	finished_item = finished_rows[0].item_code
	if finished_item != production_item:
		frappe.throw(
			_("Unexpected finished item {0}; the entry must produce {1}.").format(
				frappe.bold(finished_item), frappe.bold(production_item)
			),
			title=_("Invalid Set Manufacture Entry"),
		)

	good_sets = flt(doc.fg_completed_qty)
	if good_sets <= 0:
		frappe.throw(
			_("Set manufacture requires a positive good output quantity."),
			title=_("Invalid Set Manufacture Entry"),
		)

	bom_name = frappe.db.get_value("Work Order", work_order_name, "bom_no")
	expected = _expected_consumption(bom_name, good_sets)
	consumed = _actual_consumption(doc)

	problems = []
	for item_code, wanted in expected.items():
		got = consumed.get(item_code, 0)
		if abs(got - wanted) > _TOLERANCE:
			problems.append(
				_("{0}: expected {1}, got {2}").format(frappe.bold(item_code), wanted, got)
			)
	for item_code, got in consumed.items():
		if item_code not in expected:
			problems.append(
				_("{0}: unexpected consumption of {1}").format(frappe.bold(item_code), got)
			)

	if problems:
		frappe.throw(
			_(
				"Actual consumption of set manufacture ({0}) does not match the approved BOM composition for {1} sets. {2}"
			).format(frappe.bold(doc.name or "new entry"), frappe.bold(good_sets), "; ".join(problems)),
			title=_("Set Manufacture Consumption Mismatch"),
		)


def _expected_consumption(bom_name, sets_qty):
	bom = frappe.get_doc("BOM", bom_name)
	item_roles = {
		row.name: row.custom_manufacturing_role
		for row in frappe.get_all(
			"Item",
			filters={"name": ["in", sorted({item.item_code for item in bom.items})]},
			fields=["name", "custom_manufacturing_role"],
		)
	}

	expected = {}
	for row in bom.items:
		if item_roles.get(row.item_code) not in ("Marker", "Packaging"):
			continue
		expected[row.item_code] = expected.get(row.item_code, 0) + flt(row.stock_qty) * sets_qty
	return expected


def _actual_consumption(doc):
	"""Aggregate consumed quantities per Item code in stock units.

	Finished-item rows are outputs, not consumption; split rows for the same
	item aggregate together.
	"""
	consumed = {}
	for row in doc.items:
		if row.is_finished_item:
			continue
		qty = flt(row.qty) * (flt(row.conversion_factor) or 1)
		consumed[row.item_code] = consumed.get(row.item_code, 0) + qty
	return consumed


def _is_marker_set_item(item_code):
	return (
		frappe.db.get_value("Item", item_code, "custom_manufacturing_role", cache=True)
		== "Marker Set"
	)
