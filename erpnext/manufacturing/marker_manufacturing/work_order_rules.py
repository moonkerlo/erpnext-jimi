# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Shared managed Work Order rules for the marker workflows (plan steps 04–05).

Standard ERPNext already requires an active BOM that belongs to the
production item. The managed contract tightens two points for marker-workflow
items only (Manufacturing Role Marker / Marker Set):

- the BOM must be that same concrete production item (template BOMs are not
  accepted — every variant is manufactured against its own recipe);
- the BOM must be submitted, without the test-mode exemption the standard
  check applies, so API/import-created Work Orders obey the same contract.

For Marker Set production additionally:

- ``use_multi_level_bom`` must be disabled: set Work Orders consume the
  immediate marker and packaging inputs, never exploding marker BOMs into
  caps, ink and other raw components;
- the calculated required materials must match the immediate BOM composition.

Draft Work Orders without a BOM stay unrestricted so master-data creation
order is not accidentally constrained. Everything else — material planning,
transfer-to-WIP workflow, valuation — remains standard.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

MANAGED_PRODUCTION_ROLES = ("Marker", "Marker Set")
SET_INPUT_ROLES = ("Marker", "Packaging")


def validate_work_order_rules(doc):
	"""Enforce the managed Work Order contract during validation."""
	role = frappe.db.get_value(
		"Item", doc.production_item, "custom_manufacturing_role", cache=True
	)
	if role not in MANAGED_PRODUCTION_ROLES:
		return

	_bom_contract(doc)

	if role == "Marker Set":
		_set_production_policy(doc)


def _bom_contract(doc):
	if not doc.bom_no:
		return

	bom = frappe.get_doc("BOM", doc.bom_no)

	if bom.item.lower() != doc.production_item.lower():
		frappe.throw(
			_(
				"Work Order for {0} must use the BOM of that same concrete item; a template or different item's BOM is not accepted."
			).format(frappe.bold(doc.production_item)),
			title=_("Invalid BOM for Work Order"),
		)

	if bom.docstatus != 1:
		frappe.throw(
			_("BOM {0} must be submitted before it can be used in a Work Order.").format(
				frappe.bold(doc.bom_no)
			),
			title=_("Unsubmitted BOM in Work Order"),
		)


def _set_production_policy(doc):
	"""A Marker Set Work Order feeds directly off its approved set BOM."""
	if cint(doc.use_multi_level_bom):
		frappe.throw(
			_(
				"use_multi_level_bom must be disabled for a Marker Set Work Order: set production consumes the immediate marker and packaging inputs, without exploding marker BOMs into raw components."
			),
			title=_("Invalid Multi-Level Setting"),
		)

	if not doc.bom_no or not doc.get("required_items"):
		# Draft without a BOM: nothing to compare yet.
		return

	expected = _immediate_inputs(frappe.get_doc("BOM", doc.bom_no))
	scale = flt(doc.qty) or 1

	actual = {}
	for row in doc.required_items:
		if not row.get("include_item_in_manufacturing", 1):
			continue
		actual[row.item_code] = actual.get(row.item_code, 0) + flt(row.required_qty)

	problems = []
	for item_code, per_set in expected.items():
		required = actual.get(item_code, 0)
		if abs(required - per_set * scale) > 0.000001:
			problems.append(
				_("{0}: requires {1}, calculated {2}").format(
					frappe.bold(item_code), per_set * scale, required
				)
			)
	for item_code, calculated in actual.items():
		if item_code not in expected:
			problems.append(
				_("{0}: not part of the approved set composition").format(frappe.bold(item_code))
			)

	if problems:
		frappe.throw(
			_("Required materials of the set Work Order do not match its immediate BOM inputs. {0}").format(
				"; ".join(problems)
			),
			title=_("Set Work Order Material Mismatch"),
		)


def _immediate_inputs(bom):
	"""Expected stock-UOM consumption per finished set, from the BOM rows.

	Only Marker/Packaging role inputs appear (a managed set BOM enforces
	exactly that); the returned quantities are per one finished set.
	"""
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
		if item_roles.get(row.item_code) not in SET_INPUT_ROLES:
			continue
		expected[row.item_code] = expected.get(row.item_code, 0) + flt(row.stock_qty)
	return expected
