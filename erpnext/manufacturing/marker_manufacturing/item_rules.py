# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Server-side rules for the marker-manufacturing Item roles (plan step 01).

Isolated business logic for the marker workflows, called from the Item
controller with a targeted call. Items without a manufacturing role return
early, so unrelated standard ERPNext Items behave exactly as before.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt


def validate_item_rules(item):
	"""Enforce the marker-manufacturing Item role rules on an Item document.

	- Stockable variants inherit the template's manufacturing role, and an
	  explicit variant role must not contradict the template's role.
	- The set size only applies to Marker Sets and must be a positive whole
	  number (validated before any integer coercion reaches the database).
	- Marker Sets must be concrete stock Items: not variant templates, with
	  a discrete stock UOM, no individual color and no color-required group.
	- A set role requires a stock Item.
	- Changing the role or set size of an Item that already carries a
	  submitted BOM or stock history is rejected; identity changes need a
	  new SKU.

	Validation runs in ``Item.validate``, so form saves, imports and API
	saves are all covered.
	"""
	_inherit_template_role(item)

	role = item.get("custom_manufacturing_role")
	set_size = item.get("custom_set_size")

	if not role:
		if set_size:
			frappe.throw(
				_("Marker Set Size can only be set for Items with the Marker Set manufacturing role."),
				title=_("Invalid Marker Set Size"),
			)
		return

	if role != "Marker Set" and set_size:
		frappe.throw(
			_("Marker Set Size only applies to Items with the Marker Set manufacturing role."),
			title=_("Conflicting Manufacturing Role and Set Size"),
		)

	if item.has_variants:
		if role == "Marker Set":
			frappe.throw(
				_("Marker Sets must be concrete stock Items, not variant templates."),
				title=_("Invalid Marker Set Template"),
			)
		# Templates may carry a role; it is enforced on the stockable variants.
		return

	if not item.is_stock_item:
		frappe.throw(
			_("Items with a manufacturing role must be stock Items."),
			title=_("Manufacturing Role Requires Stock Item"),
		)

	if role == "Marker Set":
		_validate_marker_set(item, set_size)

	_validate_identity_change(item, role, set_size)


def _inherit_template_role(item):
	"""Give a variant its template's manufacturing role when it has none.

	Covers single and bulk variant creation (both paths save through the
	Item controller) and template updates (``Item.on_update`` re-saves the
	variants through the standard ``update_variants`` flow). The variant's
	color fields are never touched here; they stay resolved from the
	variant's own Color attribute.
	"""
	if not item.variant_of:
		return

	template_role = frappe.db.get_value("Item", item.variant_of, "custom_manufacturing_role")
	if not template_role:
		return

	if not item.get("custom_manufacturing_role"):
		item.custom_manufacturing_role = template_role
	elif item.custom_manufacturing_role != template_role:
		frappe.throw(
			_(
				"Manufacturing role {0} contradicts the role {1} of template {2}. Align the variant with the template or use a new SKU."
			).format(
				frappe.bold(item.custom_manufacturing_role),
				frappe.bold(template_role),
				frappe.bold(item.variant_of),
			),
			title=_("Conflicting Manufacturing Role"),
		)


def _validate_marker_set(item, set_size):
	if not set_size or cint(set_size) <= 0 or flt(set_size) != cint(set_size):
		frappe.throw(
			_("Marker Set Items require a positive whole number Marker Set Size."),
			title=_("Invalid Marker Set Size"),
		)

	if item.stock_uom and not frappe.db.get_value("UOM", item.stock_uom, "must_be_whole_number"):
		frappe.throw(
			_(
				"The stock Unit of Measure {0} of Marker Set {1} must be a whole-number (discrete) unit."
			).format(frappe.bold(item.stock_uom), frappe.bold(item.name)),
			title=_("Invalid Stock Unit of Measure for Marker Set"),
		)

	if item.custom_color_specification:
		frappe.throw(
			_("Marker Sets must not be assigned an individual Color Specification."),
			title=_("Marker Set Color Not Allowed"),
		)

	color_required = (
		frappe.db.get_value("Item Group", item.item_group, "custom_color_required")
		if item.item_group
		else 0
	)
	if color_required:
		frappe.throw(
			_("Marker Sets must not be placed in Item Groups that require an individual color."),
			title=_("Marker Set Color Group Not Allowed"),
		)


def _validate_identity_change(item, role, set_size):
	"""Block role/set-size relabeling of Items that already carry history.

	Only an existing role/set size counts as history-bearing: giving a
	first role to an unmanaged variant (propagation after the template
	gained one) is not a relabeling.
	"""
	before = item.get_doc_before_save()
	if not before:
		return

	if not (before.get("custom_manufacturing_role") or before.get("custom_set_size")):
		return

	if before.get("custom_manufacturing_role") == role and cint(before.get("custom_set_size")) == cint(set_size):
		return

	if _has_managed_history(item):
		frappe.throw(
			_(
				"Changing the manufacturing role or set size of {0} would invalidate its existing BOMs or stock history. Create a new SKU for the new identity."
			).format(frappe.bold(item.name)),
			title=_("Manufacturing Identity Change Not Allowed"),
		)


def _has_managed_history(item):
	"""True when the Item is referenced by submitted BOMs or stock movements."""
	if frappe.db.exists("BOM", {"item": item.name, "docstatus": 1}):
		return True
	return bool(frappe.db.exists("Stock Ledger Entry", {"item_code": item.name}))
