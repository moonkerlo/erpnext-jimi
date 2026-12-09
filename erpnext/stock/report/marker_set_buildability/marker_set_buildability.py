# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Marker Set Buildability — how many additional fixed sets the selected
stock can still build, per approved set BOM.

Snapshots only: eligible stock is physical on-hand minus production
reservations; nothing here reserves or guarantees anything, and per-SKU
estimates are independent (they must not be summed across set items that
compete for the same markers).
"""

import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.marker_manufacturing import availability


def execute(filters=None):
	filters = frappe._dict(filters or {})
	company = filters.get("company")
	if not company:
		frappe.throw(_("Company is required."))

	warehouses = availability.company_warehouses(company, filters.get("warehouse"))
	target = flt(filters.get("target_sets") or 0)

	set_items = _candidate_set_items(filters.get("set_item"))
	if not set_items:
		frappe.msgprint(_("No marker set items to evaluate."))
		return [], get_columns()

	eligible = availability.eligible_stock_per_item(
		sorted(set(set_items) | _all_input_items(set_items)), warehouses
	)
	finished = {item: eligible.get(item, 0) for item in set_items}

	rows = []
	for set_item in set_items:
		try:
			bom_name, required = availability.get_immediate_bom_requirements(set_item)
		except frappe.ValidationError:
			rows.append(
				["Error", set_item, _("No active submitted BOM with immediate inputs."), "", "", "", "", ""]
			)
			continue

		max_sets = availability.maximum_buildable_sets(eligible, required)
		limiting = [
			item for item, req in required.items()
			if req > 0 and flt(eligible.get(item, 0)) <= req * max_sets
		]
		shortages = availability.shortages_for_target(required, eligible, target) if target else {}

		rows.append(
			[
				"Set",
				set_item,
				bom_name,
				_("Finished in stock: {0}").format(finished.get(set_item, 0)),
				"",
				"",
				max_sets,
				", ".join(limiting) or _("—"),
			]
		)
		if target and shortages:
			rows.append(
				[
					"Shortage",
					set_item,
					"",
					", ".join(f"{item}: {flt(qty):g}" for item, qty in sorted(shortages.items())),
					"",
					"",
					"",
					"",
				]
			)

		for item, req in sorted(required.items()):
			role = frappe.db.get_value("Item", item, "custom_manufacturing_role", cache=True)
			available = flt(eligible.get(item, 0))
			rows.append(
				[
					"Input",
					set_item,
					item,
					role or "",
					flt(req),
					available,
					int(available // req) if req else 0,
					"Limiting" if item in limiting else "",
				]
			)

	return rows, get_columns()


def _candidate_set_items(set_item):
	filters = {"custom_manufacturing_role": "Marker Set", "disabled": 0}
	if set_item:
		filters["name"] = set_item
	return [row.name for row in frappe.get_all("Item", filters=filters, pluck="name")]


def _all_input_items(set_items):
	codes = set()
	for set_item in set_items:
		try:
			_, required = availability.get_immediate_bom_requirements(set_item)
		except frappe.ValidationError:
			continue
		codes.update(required)
	return codes


def get_columns():
	return [
		{"label": _("Row"), "fieldname": "row_type", "fieldtype": "Data", "width": 80},
		{"label": _("Set Item"), "fieldname": "set_item", "fieldtype": "Link", "options": "Item", "width": 160},
		{"label": _("Detail"), "fieldname": "detail", "fieldtype": "Data", "width": 200},
		{"label": _("Role / Info"), "fieldname": "info", "fieldtype": "Data", "width": 110},
		{"label": _("Required per Set"), "fieldname": "required", "fieldtype": "Float", "width": 110},
		{"label": _("Eligible Stock"), "fieldname": "value", "fieldtype": "Float", "width": 110},
		{"label": _("Max Additional Sets"), "fieldname": "finished", "fieldtype": "Data", "width": 130},
		{"label": _("Limiting"), "fieldname": "limiting", "fieldtype": "Data", "width": 160},
	]
