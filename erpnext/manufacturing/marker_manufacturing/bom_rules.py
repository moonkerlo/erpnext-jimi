# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""BOM rules for the marker-manufacturing workflows (plan step 03).

Managed recipes: submitted standard ERPNext BOMs stay the only authoritative
recipe — no custom assortment storage, no BOM generator. Outputs with the
Marker role may only consume Component-role stock Items; outputs with the
Marker Set role may only consume Marker/Packaging-role Items with a fixed,
normalized composition (the SKU identity). BOMs for unclassified outputs keep
standard ERPNext behaviour untouched.

The entry points are called from the BOM controller after the standard
quantity normalization, so form saves, API calls and imports are validated
identically. Errors are raised as translated Frappe validation errors.
"""

from collections import Counter
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import cint, flt

MANAGED_OUTPUT_ROLES = ("Marker", "Marker Set")
SET_INPUT_ROLES = ("Marker", "Packaging")


def validate_bom_rules(doc):
	"""Enforce the marker-workflow BOM rules on a BOM under validation."""
	output_role = frappe.db.get_value("Item", doc.item, "custom_manufacturing_role", cache=True)
	if output_role not in MANAGED_OUTPUT_ROLES:
		# Unclassified (or non-managed) outputs keep standard behavior.
		return

	item_info = _item_info([row.item_code for row in doc.items])

	if output_role == "Marker":
		_validate_marker_bom(doc, item_info)
	else:
		_validate_marker_set_bom(doc, item_info)


def guard_last_approved_bom(doc):
	"""Block deleting the last approved reference of a managed SKU in production.

	Cancelling a BOM keeps the record; deleting it would erase the approved
	composition reference while the SKU is already produced or stocked.
	"""
	if not doc.docstatus:
		return

	role = frappe.db.get_value("Item", doc.item, "custom_manufacturing_role", cache=True)
	if role not in MANAGED_OUTPUT_ROLES:
		return

	remaining = frappe.get_all(
		"BOM",
		filters={"item": doc.item, "name": ["!=", doc.name], "docstatus": ["in", [1, 2]]},
		limit=1,
		pluck="name",
	)
	if remaining:
		return

	if _sku_in_production(doc.item):
		frappe.throw(
			_(
				"BOM {0} is the last approved reference for {1}, which is already in production. Cancel it or move the SKU to a new BOM before deleting."
			).format(frappe.bold(doc.name), frappe.bold(doc.item)),
			title=_("Last Approved BOM Cannot Be Deleted"),
		)


def _item_info(item_codes):
	"""Batch-resolve roles and stock eligibility for the given Item codes."""
	if not item_codes:
		return {}

	info = {}
	for row in frappe.get_all(
		"Item",
		filters={"name": ["in", sorted(set(item_codes))]},
		fields=[
			"name",
			"custom_manufacturing_role",
			"is_stock_item",
			"has_variants",
			"allow_alternative_item",
		],
	):
		info[row.name] = row
	return info


def _validate_marker_bom(doc, item_info):
	for row in doc.items:
		info = item_info.get(row.item_code)
		_role_checked = _require_input_role(row, info, ("Component",), "a Marker BOM")
		_require_concrete_stock_item(row, info)
		if flt(row.stock_qty) <= 0:
			frappe.throw(
				_("BOM line {0}: quantities in a Marker BOM must be positive.").format(
					frappe.bold(row.item_code)
				),
				title=_("Invalid Marker BOM Quantity"),
			)


def _validate_marker_set_bom(doc, item_info):
	if flt(doc.quantity) != 1:
		frappe.throw(
			_("A Marker Set BOM must produce exactly one finished set (output quantity 1)."),
			title=_("Invalid Set BOM Output Quantity"),
		)

	composition = Counter()
	for row in doc.items:
		info = item_info.get(row.item_code)
		_require_input_role(row, info, SET_INPUT_ROLES, "a Marker Set BOM")
		_require_concrete_stock_item(row, info)

		if info.allow_alternative_item:
			frappe.throw(
				_("Substitutes/alternative Items are not allowed in a Marker Set BOM ({0}).").format(
					frappe.bold(row.item_code)
				),
				title=_("Alternative Item Not Allowed"),
			)

		if info.custom_manufacturing_role == "Marker":
			# Normalized stock-UOM quantity; packaging is excluded from the count.
			qty = Decimal(str(row.stock_qty or 0))
			if qty <= 0 or qty != qty.to_integral_value():
				frappe.throw(
					_(
						"Marker quantities in a set BOM must be positive whole units in stock UOM ({0})."
					).format(frappe.bold(row.item_code)),
					title=_("Invalid Marker Quantity in Set BOM"),
				)
			composition[row.item_code] += int(qty)

	set_size = cint(frappe.db.get_value("Item", doc.item, "custom_set_size", cache=True))
	total = sum(composition.values())
	if total != set_size:
		frappe.throw(
			_(
				"The set BOM for {0} must contain exactly {1} marker units in total (found {2}); repeated colors are aggregated and packaging does not count."
			).format(frappe.bold(doc.item), set_size, total),
			title=_("Set BOM Marker Count Mismatch"),
		)

	_validate_set_composition_history(doc, composition)


def _require_input_role(row, info, allowed_roles, context):
	if info is None or info.custom_manufacturing_role not in allowed_roles:
		frappe.throw(
			_("BOM line {0}: {1} may only consume Items with one of the roles: {2}.").format(
				frappe.bold(row.item_code),
				context,
				", ".join(allowed_roles),
			),
			title=_("Invalid BOM Input Role"),
		)


def _require_concrete_stock_item(row, info):
	if not info.is_stock_item or info.has_variants:
		frappe.throw(
			_(
				"BOM line {0}: inputs must be concrete stock Items; templates and non-stock Items are not allowed."
			).format(frappe.bold(row.item_code)),
			title=_("Invalid BOM Input Item"),
		)


def _validate_set_composition_history(doc, composition):
	"""Set composition is a SKU identity across revisions.

	Compares the normalized marker multiset against every retained approved
	record (submitted or cancelled) for the same output Item. Packaging or
	process details may change; the marker composition may not. A different
	assortment requires a new SKU.
	"""
	previous = frappe.get_all(
		"BOM",
		filters={
			"item": doc.item,
			"name": ["!=", doc.name or ""],
			"docstatus": ["in", [1, 2]],
		},
		pluck="name",
	)
	if not previous:
		return  # first approved recipe for this SKU

	for name in previous:
		if _stored_marker_composition(name) != composition:
			if _may_correct_before_use(doc.item):
				continue
			frappe.throw(
				_(
					"The marker composition of {0} is fixed by the previously approved BOM {1}. Revisions may change packaging or process details only; a different assortment requires a new SKU."
				).format(frappe.bold(doc.item), frappe.bold(", ".join(previous))),
				title=_("Set Composition Is Fixed"),
			)


def _stored_marker_composition(bom_name):
	composition = Counter()
	for row in frappe.get_all(
		"BOM Item",
		filters={"parent": bom_name, "parenttype": "BOM"},
		fields=["item_code", "stock_qty"],
	):
		role = frappe.db.get_value("Item", row.item_code, "custom_manufacturing_role", cache=True)
		if role != "Marker":
			continue
		qty = Decimal(str(row.stock_qty or 0))
		if qty > 0:
			composition[row.item_code] += int(qty)
	return composition


def _may_correct_before_use(item_code):
	"""Exceptional pre-use correction: System Manager only, and only while the
	SKU has not entered production (no submitted work orders, no stock movement).
	Once used, the composition is immutable and corrections need a new SKU."""
	return "System Manager" in frappe.get_roles() and not _sku_in_production(item_code)


def _sku_in_production(item_code):
	if frappe.get_all(
		"Work Order",
		filters={"production_item": item_code, "docstatus": ["in", [1, 2]]},
		limit=1,
		pluck="name",
	):
		return True
	return bool(frappe.db.exists("Stock Ledger Entry", {"item_code": item_code}))
