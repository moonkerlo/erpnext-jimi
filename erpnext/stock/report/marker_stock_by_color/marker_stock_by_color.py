# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Individual Marker Stock by Color — produced marker variants per color.

Same eligibility semantics as the component report; the tip family is derived
from the item code's trailing segment (e.g. ``-FINE`` → Fine) because tip type
is part of the marker item identity in this catalogue.
"""

import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.doctype.work_order.work_order import (
	get_reserved_qty_for_production,
)
from erpnext.manufacturing.marker_manufacturing import availability


def execute(filters=None):
	filters = frappe._dict(filters or {})
	company = filters.get("company")
	if not company:
		frappe.throw(_("Company is required."))

	warehouses = availability.company_warehouses(company, filters.get("warehouse"))

	item_filters = {"custom_manufacturing_role": "Marker", "disabled": 0}
	if filters.get("item"):
		item_filters["name"] = filters["item"]
	if filters.get("color_code"):
		item_filters["custom_color_code"] = ("like", f"%{filters['color_code']}%")

	items = {
		row.name: row
		for row in frappe.get_all(
			"Item",
			filters=item_filters,
			fields=["name", "item_name", "custom_color_code", "custom_color_family"],
		)
	}
	if not items:
		return [], get_columns()

	on_hand = availability.gather_on_hand(list(items), warehouses)

	reserved_cache = {}
	rows = []
	for (item_code, warehouse), qty in sorted(on_hand.items()):
		item = items.get(item_code)
		if item is None:
			continue
		key = (item_code, warehouse)
		if key not in reserved_cache:
			reserved_cache[key] = flt(get_reserved_qty_for_production(item_code, warehouse))
		rows.append(
			[
				item_code,
				item.item_name,
				item.custom_color_code or "",
				item.custom_color_family or "",
				_tip_from_code(item_code),
				warehouse,
				qty,
				max(0, qty - reserved_cache[key]),
			]
		)

	return rows, get_columns()


def _tip_from_code(item_code):
	parts = item_code.split("-")
	return parts[-1].capitalize() if len(parts) > 1 else ""


def get_columns():
	return [
		{"label": _("Item"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 170},
		{"label": _("Item Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 140},
		{"label": _("Color Code"), "fieldname": "color_code", "fieldtype": "Data", "width": 100},
		{"label": _("Color Family"), "fieldname": "color_family", "fieldtype": "Data", "width": 100},
		{"label": _("Tip"), "fieldname": "tip", "fieldtype": "Data", "width": 90},
		{"label": _("Warehouse"), "fieldname": "warehouse", "fieldtype": "Link", "options": "Warehouse", "width": 140},
		{"label": _("On Hand"), "fieldname": "on_hand", "fieldtype": "Float", "width": 100},
		{"label": _("Eligible (Unreserved)"), "fieldname": "eligible", "fieldtype": "Float", "width": 130},
	]
