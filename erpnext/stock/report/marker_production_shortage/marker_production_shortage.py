# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Production Shortage — what is missing to reach a target set count.

Only markers that are actually short are expanded into their raw component
demand; shared components are aggregated across all missing variants BEFORE
netting against component stock. Packaging shortages stay separate. Missing
approved BOMs surface as explicit errors. Nothing is ordered or reserved.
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
	set_item = filters.get("set_item")
	if not set_item:
		frappe.throw(_("Set Item is required."))
	target = flt(filters.get("target_qty") or 0)
	if target <= 0:
		frappe.throw(_("Target Quantity must be a positive number."))

	warehouses = availability.company_warehouses(company, filters.get("warehouse"))
	_, required = availability.get_immediate_bom_requirements(set_item)

	item_roles = {
		row.name: row.custom_manufacturing_role
		for row in frappe.get_all(
			"Item",
			filters={"name": ["in", sorted(required)]},
			fields=["name", "custom_manufacturing_role"],
		)
	}
	codes = sorted(set(required) | {set_item})
	eligible = availability.eligible_stock_per_item(codes, warehouses)

	rows = [
		[
			"Target",
			set_item,
			"",
			target,
			eligible.get(set_item, 0),
			"",
			_("Finished sets are reported separately; buildability is additional only."),
		]
	]

	marker_shortages = {}
	packaging_shortages = {}
	for item_code, per_set in required.items():
		needed = per_set * target
		shortage = needed - flt(eligible.get(item_code, 0))
		if shortage <= 0:
			continue
		if item_roles.get(item_code) == "Marker":
			marker_shortages[item_code] = shortage
		else:
			packaging_shortages[item_code] = shortage

	for item_code, shortage in sorted(marker_shortages.items()):
		rows.append(
			["Missing Marker", item_code, "", flt(shortage), flt(eligible.get(item_code, 0)), "", ""]
		)
	for item_code, shortage in sorted(packaging_shortages.items()):
		rows.append(
			["Missing Packaging", item_code, "", flt(shortage), flt(eligible.get(item_code, 0)), "", ""]
		)

	if marker_shortages:
		demand = availability.aggregate_component_demand(
			availability.explode_marker_components(marker, qty)
			for marker, qty in marker_shortages.items()
		)
		component_eligible = availability.eligible_stock_per_item(sorted(demand), warehouses)
		for item_code, needed in sorted(demand.items()):
			shortage = needed - flt(component_eligible.get(item_code, 0))
			rows.append(
				[
					"Component Demand",
					item_code,
					"",
					flt(needed),
					flt(component_eligible.get(item_code, 0)),
					flt(max(0, shortage)),
					_("Aggregated across all missing markers before netting."),
				]
			)

	return rows, get_columns()


def get_columns():
	return [
		{"label": _("Section"), "fieldname": "section", "fieldtype": "Data", "width": 140},
		{"label": _("Item"), "fieldname": "item", "fieldtype": "Link", "options": "Item", "width": 170},
		{"label": _("Info"), "fieldname": "info", "fieldtype": "Data", "width": 120},
		{"label": _("Required / Demand"), "fieldname": "required", "fieldtype": "Float", "width": 130},
		{"label": _("Eligible Stock"), "fieldname": "eligible", "fieldtype": "Float", "width": 110},
		{"label": _("Shortage"), "fieldname": "shortage", "fieldtype": "Float", "width": 100},
		{"label": _("Note"), "fieldname": "note", "fieldtype": "Data", "width": 260},
	]
