# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""Provision the JIMI business roles (Step 03 §1). Idempotent; safe twice.

R2/QMS role names arrive with their owning tasks (JIMI-007/009) to avoid
provisioning strings the docs have not frozen yet.
"""

import frappe

JIMI_ROLES = (
	"JIMI Admin",
	"JIMI PMC",
	"JIMI Warehouse",
	"JIMI Workshop Supervisor",
)


def execute():
	for role_name in JIMI_ROLES:
		if not frappe.db.exists("Role", role_name):
			frappe.get_doc(
				{"doctype": "Role", "role_name": role_name, "desk_access": 0}
			).insert(ignore_permissions=True)
