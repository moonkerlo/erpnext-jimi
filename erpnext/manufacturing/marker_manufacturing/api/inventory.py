# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""Scoped inventory reads (Step 04 §2): balances, movements, dashboard.

Every query is restricted to the caller's authorized companies/warehouses via
the JIMI-003 scope seam; cost fields appear only with ``valuation.read``.
"""

import frappe
from frappe.query_builder import DocType
from frappe.query_builder import functions
from frappe.utils import add_days, nowdate

from ..common.contracts import LIST_LIMIT_DEFAULT, bounded_limit
from ..common.errors import JimiCodes, jimi_error
from ..security.capabilities import require_company, resolve_scope


def _page(page):
	try:
		return max(0, int(page))
	except (TypeError, ValueError):
		return 0


def _scoped_warehouses(user, company, warehouses=None):
	require_company(user, company)
	scope = resolve_scope(user)
	allowed = scope["warehouses"]
	if not allowed:
		jimi_error(JimiCodes.SCOPE_DENIED, "no warehouse is assigned to this user")
	requested = warehouses if isinstance(warehouses, list) and warehouses else (
		[warehouses] if warehouses else allowed
	)
	for wh in requested:
		if wh not in allowed:
			jimi_error(JimiCodes.SCOPE_DENIED, f"warehouse '{wh}' is outside the authorized scope")
		if frappe.db.get_value("Warehouse", wh, "company") != company:
			jimi_error(JimiCodes.SCOPE_DENIED, f"warehouse '{wh}' does not belong to company '{company}'")
	return requested


@frappe.whitelist()
def stock_balance(company, warehouses=None, q=None, role=None, color=None, page=0):
	Bin, Item = DocType("Bin"), DocType("Item")
	wh_list = _scoped_warehouses(frappe.session.user, company, warehouses)
	conds = [Bin.warehouse.isin(wh_list), Bin.actual_qty != 0, Item.disabled == 0]
	if q:
		like = f"%{q}%"
		conds.append(Item.name.like(like) | Item.item_name.like(like))
	if role:
		conds.append(Item.custom_manufacturing_role == role)
	if color:
		conds.append(Item.custom_color_code == color)
	base = frappe.qb.from_(Bin).join(Item).on(Bin.item_code == Item.name).where(conds[0])
	for c in conds[1:]:
		base = base.where(c)
	limit = bounded_limit(LIST_LIMIT_DEFAULT)
	total = base.select(functions.Count("*")).run()[0][0]
	rows = (
		base.select(Bin.warehouse, Bin.actual_qty, Item.name.as_("item_code"), Item.item_name,
					Item.stock_uom, Item.custom_manufacturing_role, Item.custom_color_code)
		.orderby(Item.name, Bin.warehouse).limit(limit).offset(_page(page) * limit).run(as_dict=True)
	)
	return {"rows": rows, "total": total, "has_more": (_page(page) + 1) * limit < total,
			"as_of": frappe.utils.now(), "limit": limit}


@frappe.whitelist()
def stock_movements(company, warehouse=None, item=None, from_date=None, to_date=None, page=0):
	SLE = DocType("Stock Ledger Entry")
	wh_list = _scoped_warehouses(frappe.session.user, company, [warehouse] if warehouse else None)
	conds = [SLE.warehouse.isin(wh_list), SLE.is_cancelled == 0, SLE.company == company]
	to_date = to_date or nowdate()
	from_date = from_date or add_days(to_date, -30)
	conds.append(SLE.posting_date.between(from_date, to_date))
	if item:
		conds.append(SLE.item_code == item)
	base = frappe.qb.from_(SLE).where(conds[0])
	for c in conds[1:]:
		base = base.where(c)
	scope = resolve_scope(frappe.session.user)
	show_rates = "valuation.read" in scope["capabilities"]
	fields = [SLE.posting_date, SLE.item_code, SLE.warehouse, SLE.actual_qty,
			  SLE.voucher_type,
			  SLE.voucher_no]
	limit = bounded_limit(LIST_LIMIT_DEFAULT)
	total = base.select(functions.Count("*")).run()[0][0]
	rows = (
		base.select(*fields).orderby(SLE.posting_date, SLE.voucher_no)
		.limit(limit).offset(_page(page) * limit).run(as_dict=True)
	)
	if show_rates:
		rates = {
			(r["voucher_type"], r["voucher_no"]): r
			for r in base.select(SLE.voucher_type, SLE.voucher_no, SLE.incoming_rate, SLE.outgoing_rate)
			.limit(limit).offset(_page(page) * limit).run(as_dict=True)
		}
		for r in rows:
			extra = rates.get((r.get("voucher_type"), r.get("voucher_no")), {})
			r["incoming_rate"] = extra.get("incoming_rate")
			r["outgoing_rate"] = extra.get("outgoing_rate")
	else:
		for r in rows:
			r.pop("incoming_rate", None)
	return {"rows": rows, "total": total, "has_more": (_page(page) + 1) * limit < total,
			"as_of": frappe.utils.now(), "limit": limit, "rates_included": show_rates}


@frappe.whitelist()
def dashboard(company, warehouse=None):
	Bin, Item, SLE = DocType("Bin"), DocType("Item"), DocType("Stock Ledger Entry")
	wh_list = _scoped_warehouses(frappe.session.user, company, [warehouse] if warehouse else None)
	in_stock = (
		frappe.qb.from_(Bin).join(Item).on(Bin.item_code == Item.name)
		.where(Bin.warehouse.isin(wh_list) & (Bin.actual_qty > 0) & (Item.disabled == 0))
		.select(functions.Count("*"), frappe.qb.Sum(Bin.actual_qty)).run(as_dict=True)[0]
	)
	movements_30d = (
		frappe.qb.from_(SLE)
		.where(SLE.warehouse.isin(wh_list) & SLE.is_cancelled == 0 & SLE.posting_date >= add_days(nowdate(), -30))
		.select(functions.Count("*")).run()[0][0]
	)
	return {
		"as_of": frappe.utils.now(),
		"in_stock_items": in_stock[0],
		"total_units": float(in_stock[1] or 0),
		"movements_30d": movements_30d,
		"warehouse_count": len(wh_list),
	}
