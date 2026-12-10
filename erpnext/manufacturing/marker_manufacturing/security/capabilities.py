# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""Company/warehouse/capability scope resolution (Step 03 §2 server enforcement).

Fail closed: a user without effective JIMI Access Assignment rows has no
scoped companies, warehouses or capabilities. Assignments are the single
source of scope; these helpers are only consulted on JIMI endpoints, so
native Desk behavior for ordinary users is untouched.
"""

import frappe

from ..common.errors import JimiCodes, jimi_error

#: Capability tokens frozen for the R1 contract surface (Step 03 §1 matrix).
#: R2 tokens are intentionally absent until JIMI-007/009 extend the contract.
R1_CAPABILITIES = frozenset(
	{
		"stock.read",
		"master.read",
		"master.manage",
		"movement.read",
		"movement.execute",
		"count.read",
		"count.enter",
		"count.review",
		"valuation.read",
		"report.read",
	}
)


def _assignment_rows(user):
	return frappe.get_all(
		"JIMI Access Assignment",
		filters={"user": user, "enabled": 1},
		fields=["company", "warehouses", "capabilities"],
	)


def resolve_scope(user=None):
	"""Authoritative scope dict; union across all enabled assignments."""
	user = user or frappe.session.user
	companies, warehouses, capabilities = [], [], set()
	for row in _assignment_rows(user):
		if row.company and row.company not in companies:
			companies.append(row.company)
		for warehouse in (row.warehouses or "").split(","):
			warehouse = warehouse.strip()
			if warehouse and warehouse not in warehouses:
				warehouses.append(warehouse)
		for cap in (row.capabilities or "").split(","):
			cap = cap.strip()
			if cap:
				capabilities.add(cap)
	return {
		"user": user,
		"companies": companies,
		"warehouses": warehouses,
		"capabilities": sorted(capabilities & R1_CAPABILITIES),
		"unknown_capabilities": sorted(capabilities - R1_CAPABILITIES),
	}


def scope_payload(user=None):
	"""Frozen contract fixture shared with downstream consumers (005/016)."""
	scope = resolve_scope(user)
	return {
		"user": scope["user"],
		"companies": scope["companies"],
		"warehouses": scope["warehouses"],
		"capabilities": scope["capabilities"],
	}


def require_capability(user, capability):
	scope = resolve_scope(user)
	if capability not in scope["capabilities"]:
		jimi_error(JimiCodes.SCOPE_DENIED, f"capability '{capability}' is not granted")


def require_company(user, company):
	scope = resolve_scope(user)
	if company not in scope["companies"]:
		jimi_error(JimiCodes.SCOPE_DENIED, f"company '{company}' is outside the authorized scope")


def require_warehouse(user, warehouse):
	scope = resolve_scope(user)
	if warehouse not in scope["warehouses"]:
		jimi_error(JimiCodes.SCOPE_DENIED, f"warehouse '{warehouse}' is outside the authorized scope")


def require_transfer(user, source_warehouse, target_warehouse):
	"""Both sides must be authorized; one-sided access never transfers (Step 03 §1)."""
	require_warehouse(user, source_warehouse)
	require_warehouse(user, target_warehouse)
