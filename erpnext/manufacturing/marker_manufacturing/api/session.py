# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""Session context endpoint (Step 04 §2: GET session.get_session_context)."""

import frappe

from ..security.capabilities import resolve_scope


@frappe.whitelist()
def get_session_context():
	"""Allowed roles/capabilities/companies/warehouses for the session user.

	Read-only; the frontend uses this for menus and routes, never for
	authorization (Step 03 §2). Unassigned users receive empty scope.
	"""
	user = frappe.session.user
	scope = resolve_scope(user)
	return {
		"user": user,
		"full_name": frappe.db.get_value("User", user, "full_name") or user,
		"roles": frappe.get_roles(user),
		"capabilities": scope["capabilities"],
		"companies": scope["companies"],
		"warehouses": scope["warehouses"],
	}
