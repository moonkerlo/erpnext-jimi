# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Register custom_manufacturing_role as a variant-copied field.

The standard variant creation/update flow (copy_attributes_to_variant)
copies required fields plus every field registered under ``Variant Field``
from a template to its variants. Registering the manufacturing role lets
created and updated variants inherit the template's role through the
standard mechanism; the server-side rules in
``erpnext.manufacturing.marker_manufacturing.item_rules`` remain the
backstop for direct/API variant creation and for the role-consistency
checks. Idempotent.
"""

import frappe


def execute():
	if frappe.db.exists("Variant Field", {"field_name": "custom_manufacturing_role"}):
		return

	frappe.get_doc(
		{"doctype": "Variant Field", "field_name": "custom_manufacturing_role"}
	).insert(ignore_permissions=True)
