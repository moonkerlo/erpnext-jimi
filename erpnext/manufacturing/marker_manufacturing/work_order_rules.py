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

Draft Work Orders without a BOM stay unrestricted so master-data creation
order is not accidentally constrained. Everything else — material planning,
transfer-to-WIP workflow, valuation — remains standard.
"""

import frappe
from frappe import _

MANAGED_PRODUCTION_ROLES = ("Marker", "Marker Set")


def validate_work_order_rules(doc):
	"""Enforce the managed Work Order BOM contract during validation."""
	role = frappe.db.get_value(
		"Item", doc.production_item, "custom_manufacturing_role", cache=True
	)
	if role not in MANAGED_PRODUCTION_ROLES or not doc.bom_no:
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
