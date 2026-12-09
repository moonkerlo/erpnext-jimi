# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Shared availability and buildability math for the marker reports (step 06).

Pure calculation helpers are separated from the site queries so the report
tests can verify the arithmetic directly. Stock is fetched in bounded batch
queries; reservations use the standard v16 work-order reservation helper.
Eligible stock = physical on-hand minus production reservations, clamped at
zero. The reports are snapshots: they never reserve stock or write anything.
"""

import frappe
from frappe import _
from frappe.utils import flt

from erpnext.manufacturing.doctype.work_order.work_order import (
	get_reserved_qty_for_production,
)


# --- pure calculations ---------------------------------------------------------


def maximum_buildable_sets(available_per_input, required_per_set):
	"""Max whole sets producible from the given eligible quantities.

	Every immediate input (including packaging) bounds the result; a missing
	input or a zero requirement bounds it to zero as well.
	"""
	if not required_per_set:
		return 0
	limits = []
	for item_code, required in required_per_set.items():
		available = flt(available_per_input.get(item_code, 0))
		if required <= 0 or available <= 0:
			return 0
		limits.append(int(available // required))
	return min(limits) if limits else 0


def shortages_for_target(required_per_set, available_per_input, target_sets):
	"""Per-input shortfall against a target set count (never negative)."""
	target = flt(target_sets)
	shortages = {}
	for item_code, required in required_per_set.items():
		needed = required * target
		shortage = needed - flt(available_per_input.get(item_code, 0))
		if shortage > 0:
			shortages[item_code] = shortage
	return shortages


def aggregate_component_demand(component_demands):
	"""Aggregate shared raw-component demand across missing marker variants.

	Demand must be aggregated BEFORE netting against component stock so a
	component shared by several missing markers is counted once in total.
	"""
	demand = {}
	for components in component_demands:
		for item_code, qty in components.items():
			demand[item_code] = demand.get(item_code, 0) + qty
	return demand


# --- site helpers ---------------------------------------------------------------


def company_warehouses(company, selected=None):
	"""Warehouses of the company, optionally narrowed by user selection."""
	if not company:
		frappe.throw(_("Company is required for this report."))
	filters = {"company": company}
	if selected:
		filters["name"] = ["in", selected if isinstance(selected, list) else [selected]]
	return [row.name for row in frappe.get_all("Warehouse", filters=filters, pluck="name")]


def gather_on_hand(item_codes, warehouses):
	"""Batch fetch physical on-hand per (item, warehouse); no per-row queries."""
	if not item_codes or not warehouses:
		return {}
	on_hand = {}
	for row in frappe.get_all(
		"Bin",
		filters={"item_code": ["in", item_codes], "warehouse": ["in", warehouses]},
		fields=["item_code", "warehouse", "actual_qty"],
	):
		key = (row.item_code, row.warehouse)
		on_hand[key] = on_hand.get(key, 0) + flt(row.actual_qty)
	return on_hand


def eligible_stock_per_item(item_codes, warehouses):
	"""Eligible (unreserved) stock per item across the given warehouses."""
	on_hand = gather_on_hand(item_codes, warehouses)
	totals = {}
	for (item_code, _warehouse), qty in on_hand.items():
		totals[item_code] = totals.get(item_code, 0) + qty

	eligible = {}
	for item_code in item_codes:
		physical = totals.get(item_code, 0)
		reserved = 0.0
		for warehouse in warehouses:
			reserved += flt(get_reserved_qty_for_production(item_code, warehouse))
		eligible[item_code] = max(0, physical - reserved)
	return eligible


def get_immediate_bom_requirements(set_item):
	"""Approved set BOM and its per-set immediate input requirements.

	Returns (bom_name, {item_code: quantity per finished set}) in stock units,
	normalised by the BOM output quantity. Raises an explicit error when there
	is no usable BOM or no immediate Marker/Packaging inputs — never a
	misleading zero-capacity result.
	"""
	boms = frappe.get_all(
		"BOM",
		filters={"item": set_item, "docstatus": 1, "is_active": 1},
		pluck="name",
		order_by="is_default desc, modified desc",
	)
	if not boms:
		frappe.throw(
			_("No active submitted BOM found for set item {0}.").format(frappe.bold(set_item)),
			title=_("Missing Set BOM"),
		)

	bom = frappe.get_doc("BOM", boms[0])
	output_qty = flt(bom.quantity) or 1

	item_roles = {
		row.name: row.custom_manufacturing_role
		for row in frappe.get_all(
			"Item",
			filters={"name": ["in", sorted({item.item_code for item in bom.items})]},
			fields=["name", "custom_manufacturing_role"],
		)
	}

	requirements = {}
	for item in bom.items:
		if item_roles.get(item.item_code) not in ("Marker", "Packaging"):
			continue
		requirements[item.item_code] = (
			requirements.get(item.item_code, 0) + flt(item.stock_qty)
		) / output_qty

	if not requirements:
		frappe.throw(
			_("BOM {0} of {1} has no immediate Marker/Packaging inputs.").format(
				frappe.bold(bom.name), frappe.bold(set_item)
			),
			title=_("Empty Set BOM"),
		)
	return bom.name, requirements


def explode_marker_components(marker_item, qty):
	"""Raw-component demand for `qty` units of a marker, BOM-normalised.

	Used only for markers that are actually missing; shared components are
	aggregated by the caller before netting against stock.
	"""
	boms = frappe.get_all(
		"BOM",
		filters={"item": marker_item, "docstatus": 1, "is_active": 1},
		pluck="name",
		order_by="is_default desc, modified desc",
	)
	if not boms:
		frappe.throw(
			_("No active submitted BOM found for marker {0}; shortage expansion is not possible.").format(
				frappe.bold(marker_item)
			),
			title=_("Missing Marker BOM"),
		)

	bom = frappe.get_doc("BOM", boms[0])
	output_qty = flt(bom.quantity) or 1
	scale = flt(qty) / output_qty

	demand = {}
	for item in bom.items:
		demand[item.item_code] = demand.get(item.item_code, 0) + flt(item.stock_qty) * scale
	return demand
