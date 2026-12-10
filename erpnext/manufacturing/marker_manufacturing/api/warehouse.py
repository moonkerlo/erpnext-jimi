# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""Warehouse movement API (Step 04 §2): advisory preview and idempotent
submission of standard Stock Entries, plus scoped transaction reads and the
request-status probe for uncertain outcomes. No direct Bin/SLE writes; all
stock effects flow through native documents under native permissions.
"""

import json

import frappe
from erpnext.stock.utils import get_stock_balance

from ..common.contracts import LIST_LIMIT_DEFAULT, bounded_limit, validate_request_id
from ..common.errors import JimiCodes, jimi_error
from ..security import requests as jimi_requests
from ..security.capabilities import require_capability, require_company, require_warehouse, resolve_scope

ALLOWED_PURPOSES = ("Material Receipt", "Material Issue", "Material Transfer")
PAYLOAD_KEYS = {
	"company", "purpose", "source_warehouse", "target_warehouse",
	"lines", "reference", "remarks",
}


def _page(page):
	try:
		return max(0, int(page))
	except (TypeError, ValueError):
		return 0


def _as_payload(payload):
	if isinstance(payload, str):
		try:
			payload = json.loads(payload or "{}")
		except ValueError:
			jimi_error(JimiCodes.VALIDATION, "payload must be a JSON object")
	if not isinstance(payload, dict):
		jimi_error(JimiCodes.VALIDATION, "payload must be a JSON object")
	unknown = set(payload) - PAYLOAD_KEYS
	if unknown:
		jimi_error(JimiCodes.VALIDATION, f"unsupported payload keys: {sorted(unknown)}")
	return payload


def _normalize(payload):
	data = _as_payload(payload)
	company = data.get("company")
	purpose = data.get("purpose")
	if not company:
		jimi_error(JimiCodes.VALIDATION, "company is required")
	if purpose not in ALLOWED_PURPOSES:
		jimi_error(JimiCodes.VALIDATION, f"purpose must be one of: {', '.join(ALLOWED_PURPOSES)}")
	source, target = data.get("source_warehouse"), data.get("target_warehouse")
	if purpose == "Material Receipt" and not target:
		jimi_error(JimiCodes.VALIDATION, "target_warehouse is required for Material Receipt")
	if purpose == "Material Issue" and not source:
		jimi_error(JimiCodes.VALIDATION, "source_warehouse is required for Material Issue")
	if purpose == "Material Transfer" and (not source or not target):
		jimi_error(JimiCodes.VALIDATION, "source_warehouse and target_warehouse are required for Material Transfer")
	if purpose == "Material Transfer" and source == target:
		jimi_error(JimiCodes.VALIDATION, "source and target warehouse must differ for Material Transfer")
	lines = data.get("lines")
	if not isinstance(lines, list) or not lines:
		jimi_error(JimiCodes.VALIDATION, "lines must be a non-empty list")
	seen = set()
	for line in lines:
		if not isinstance(line, dict) or not line.get("item_code"):
			jimi_error(JimiCodes.VALIDATION, "every line needs an item_code")
		code = line["item_code"]
		if code in seen:
			jimi_error(JimiCodes.VALIDATION, f"duplicate line for item {code}")
		seen.add(code)
		qty = line.get("qty")
		if isinstance(qty, bool) or not isinstance(qty, (int, float)) or qty <= 0:
			jimi_error(JimiCodes.VALIDATION, f"qty for {code} must be a positive number")
	return {
		"company": company, "purpose": purpose,
		"source_warehouse": source, "target_warehouse": target,
		"lines": lines, "reference": data.get("reference"),
		"remarks": data.get("remarks") or "",
	}


def _check_scope(user, data):
	require_company(user, data["company"])

	def belongs(warehouse):
		if frappe.db.get_value("Warehouse", warehouse, "company") != data["company"]:
			jimi_error(JimiCodes.SCOPE_DENIED, f"warehouse '{warehouse}' does not belong to company '{data['company']}'")

	if data["purpose"] == "Material Receipt":
		require_warehouse(user, data["target_warehouse"])
		belongs(data["target_warehouse"])
	elif data["purpose"] == "Material Issue":
		require_warehouse(user, data["source_warehouse"])
		belongs(data["source_warehouse"])
	else:
		require_warehouse(user, data["source_warehouse"])
		require_warehouse(user, data["target_warehouse"])
		belongs(data["source_warehouse"])
		belongs(data["target_warehouse"])


def _line_issues(data):
	"""[(message, blocking)] — server-side validation of every movement line."""
	issues = []
	allow_negative = frappe.db.get_single_value("Stock Settings", "allow_negative_stock")
	for line in data["lines"]:
		code = line["item_code"]
		if not frappe.db.exists("Item", code):
			issues.append((f"item '{code}' does not exist", True))
			continue
		item = frappe.get_doc("Item", code)
		if item.disabled:
			issues.append((f"item '{code}' is disabled", True))
			continue
		if not item.is_stock_item:
			issues.append((f"item '{code}' is not a stock item", True))
			continue
		uom = line.get("uom") or item.stock_uom
		if uom != item.stock_uom:
			issues.append((f"item '{code}' moves in stock UOM '{item.stock_uom}' only in R1", True))
			continue
		if data["purpose"] in ("Material Issue", "Material Transfer"):
			available = get_stock_balance(code, data["source_warehouse"])
			if available < line["qty"] and not allow_negative:
				issues.append((
					f"insufficient stock for '{code}' at '{data['source_warehouse']}' "
					f"(available {available:g}, requested {line['qty']:g})",
					True,
				))
	return issues


def _build_stock_entry(data):
	ste = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": data["purpose"],
			"purpose": data["purpose"],
			"company": data["company"],
		}
	)
	if data["purpose"] == "Material Receipt":
		ste.to_warehouse = data["target_warehouse"]
	elif data["purpose"] == "Material Issue":
		ste.from_warehouse = data["source_warehouse"]
	else:
		ste.from_warehouse = data["source_warehouse"]
		ste.to_warehouse = data["target_warehouse"]
	for line in data["lines"]:
		item = frappe.get_doc("Item", line["item_code"])
		row = {"item_code": item.name, "qty": line["qty"], "stock_uom": item.stock_uom}
		if data["purpose"] == "Material Receipt":
			row["t_warehouse"] = data["target_warehouse"]
		elif data["purpose"] == "Material Issue":
			row["s_warehouse"] = data["source_warehouse"]
		else:
			row["s_warehouse"] = data["source_warehouse"]
			row["t_warehouse"] = data["target_warehouse"]
		ste.append("items", row)
	if data.get("remarks"):
		ste.remarks = data["remarks"]
	return ste


@frappe.whitelist()
def preview_movement(payload):
	"""Advisory only: normalized draft, warnings, no stock write, no reservation."""
	user = frappe.session.user
	data = _normalize(payload)
	_check_scope(user, data)
	issues = _line_issues(data)
	blocking = [m for m, flagged in issues if flagged]
	if blocking:
		jimi_error(JimiCodes.VALIDATION, "; ".join(blocking))
	warnings = [m for m, flagged in issues if not flagged]
	return {
		"preview": {
			"company": data["company"], "purpose": data["purpose"],
			"source_warehouse": data["source_warehouse"], "target_warehouse": data["target_warehouse"],
			"lines": [
				{"item_code": l["item_code"], "qty": l["qty"],
				 "stock_uom": frappe.db.get_value("Item", l["item_code"], "stock_uom")}
				for l in data["lines"]
			],
		},
		"warnings": warnings,
		"as_of": frappe.utils.now(),
	}


@frappe.whitelist()
def submit_movement(payload, request_id=None):
	"""Idempotent submission of a native, submitted Stock Entry."""
	user = frappe.session.user
	if not request_id:
		jimi_error(JimiCodes.VALIDATION, "request_id is required")
	request_id = validate_request_id(request_id)
	data = _normalize(payload)
	record, replayed = jimi_requests.claim_or_read_request(
		user, "warehouse.submit_movement", request_id,
		company=data["company"], payload={"movement": data},
	)
	if replayed:
		_check_scope(user, data)  # re-authorize on replay
		if record.status == "Committed":
			return {
				"doctype": record.result_doctype, "name": record.result_name,
				"docstatus": frappe.db.get_value(record.result_doctype, record.result_name, "docstatus"),
				"request_id": request_id,
			}
		return {"doctype": "Stock Entry", "name": None, "request_id": request_id, "pending": True}
	_check_scope(user, data)
	issues = _line_issues(data)
	if issues:
		jimi_error(JimiCodes.VALIDATION, "; ".join(m for m, _ in issues))
	ste = _build_stock_entry(data)
	ste.insert()
	ste.submit()
	jimi_requests.commit_request(record, "Stock Entry", ste.name)
	return {"doctype": "Stock Entry", "name": ste.name, "docstatus": ste.docstatus, "request_id": request_id}


@frappe.whitelist()
def list_transactions(company, purpose=None, warehouse=None, page=0):
	require_company(frappe.session.user, company)
	scope = resolve_scope(frappe.session.user)
	limit = bounded_limit(LIST_LIMIT_DEFAULT)
	filters = {"company": company, "purpose": ["in", list(ALLOWED_PURPOSES)], "docstatus": ["in", [0, 1]]}
	if purpose:
		filters["purpose"] = purpose
	candidates = frappe.get_all(
		"Stock Entry", filters=filters, fields=["name"], order_by="creation desc", limit=200,
	)
	allowed = set(scope["warehouses"])
	rows = []
	for cand in candidates:
		doc = frappe.get_doc("Stock Entry", cand.name)
		touches = {w for w in (doc.from_warehouse, doc.to_warehouse,
			*(r.s_warehouse for r in doc.items), *(r.t_warehouse for r in doc.items)) if w}
		if warehouse:
			if warehouse not in touches:
				continue
		elif not (touches & allowed):
			continue
		rows.append({
			"name": doc.name, "purpose": doc.purpose, "docstatus": doc.docstatus,
			"creation": str(doc.creation), "remarks": doc.remarks,
			"warehouses": sorted(touches),
		})
		if len(rows) > _page(page) * limit + limit:
			break
	has_more = len(rows) > _page(page) * limit + limit
	rows = rows[_page(page) * limit: _page(page) * limit + limit]
	total = frappe.db.count("Stock Entry", {"company": company, "purpose": ["in", list(ALLOWED_PURPOSES)]})
	return {"rows": rows, "total": total, "has_more": has_more,
			"as_of": frappe.utils.now(), "limit": limit}


@frappe.whitelist()
def transaction_detail(name):
	doc = frappe.get_doc("Stock Entry", name)
	scope = resolve_scope(frappe.session.user)
	require_company(frappe.session.user, doc.company)
	touches = {w for w in (doc.from_warehouse, doc.to_warehouse,
		*(r.s_warehouse for r in doc.items), *(r.t_warehouse for r in doc.items)) if w}
	if not (touches & set(scope["warehouses"])):
		jimi_error(JimiCodes.SCOPE_DENIED, "transaction is outside the user's warehouse scope")
	data = {
		"name": doc.name, "purpose": doc.purpose, "docstatus": doc.docstatus,
		"company": doc.company, "remarks": doc.remarks,
		"from_warehouse": doc.from_warehouse, "to_warehouse": doc.to_warehouse,
		"posting_date": str(doc.posting_date) if doc.posting_date else None,
		"items": [
			{"item_code": r.item_code, "qty": r.qty, "stock_uom": r.stock_uom} for r in doc.items
		],
	}
	if "valuation.read" in scope["capabilities"]:
		data["items"] = [
			{**row, "basic_rate": r.get("basic_rate")}
			for row, r in zip(data["items"], doc.items)
		]
	return data


@frappe.whitelist()
def request_status(operation, request_id):
	"""Uncertain-outcome probe; never reveals another user's record."""
	record = frappe.db.get_value(
		"JIMI Request",
		{"request_id": request_id, "actor": frappe.session.user, "operation": operation},
		["status", "result_doctype", "result_name"],
		as_dict=True,
	)
	if not record:
		return {"confirmed": False, "reference": None}
	confirmed = record.status == "Committed"
	return {
		"confirmed": confirmed,
		"reference": (
			{"doctype": record.result_doctype, "name": record.result_name} if confirmed else None
		),
	}


# ---- Count workflow (JIMI Stock Count + standard reconciliation handoff) ----


def _count_create_scope(user, company, warehouse):
	require_capability(user, "count.enter")
	require_company(user, company)
	require_warehouse(user, warehouse)


def _count_review_scope(user, doc):
	require_capability(user, "count.review")
	require_company(user, doc.company)
	require_warehouse(user, doc.warehouse)
	if doc.status not in ("Draft", "Returned"):
		jimi_error(JimiCodes.VALIDATION, f"count '{doc.name}' is not reviewable in status '{doc.status}'")


@frappe.whitelist()
def save_count(company, warehouse, rows, observed_at=None, request_id=None):
	"""Restricted count draft; no ledger effect. Idempotent per request_id."""
	user = frappe.session.user
	if not request_id:
		jimi_error(JimiCodes.VALIDATION, "request_id is required")
	request_id = validate_request_id(request_id)
	_count_create_scope(user, company, warehouse)
	if isinstance(rows, str):
		rows = json.loads(rows or "[]")
	if not isinstance(rows, list) or not rows:
		jimi_error(JimiCodes.VALIDATION, "rows must be a non-empty list of {item_code, counted_qty}")
	record, replayed = jimi_requests.claim_or_read_request(
		user, "warehouse.save_count", request_id, company=company,
		payload={"company": company, "warehouse": warehouse, "rows": rows, "observed_at": str(observed_at or "")},
	)
	if replayed:
		if record.status == "Committed":
			return {"doctype": "JIMI Stock Count", "name": record.result_name, "request_id": request_id}
		return {"doctype": "JIMI Stock Count", "name": None, "request_id": request_id, "pending": True}
	count = frappe.get_doc(
		{
			"doctype": "JIMI Stock Count",
			"company": company,
			"warehouse": warehouse,
			"observed_at": observed_at or frappe.utils.now(),
			"status": "Draft",
		}
	)
	seen = set()
	for row in rows:
		code = (row or {}).get("item_code")
		qty = (row or {}).get("counted_qty")
		if not code or code in seen:
			jimi_error(JimiCodes.VALIDATION, "each row needs a unique item_code")
		seen.add(code)
		if not frappe.db.exists("Item", code):
			jimi_error(JimiCodes.VALIDATION, f"item '{code}' does not exist")
		item = frappe.get_doc("Item", code)
		if isinstance(qty, bool) or not isinstance(qty, (int, float)) or qty < 0:
			jimi_error(JimiCodes.VALIDATION, f"counted_qty for '{code}' must be a non-negative number")
		count.append(
			"counts",
			{
				"item_code": code,
				"counted_qty": qty,
				"uom": item.stock_uom,
				"system_qty_at_count": get_stock_balance(code, warehouse),
			},
		)
	count.insert()
	jimi_requests.commit_request(record, "JIMI Stock Count", count.name)
	return {"doctype": "JIMI Stock Count", "name": count.name, "request_id": request_id}


@frappe.whitelist()
def list_counts(company, warehouse=None, page=0):
	user = frappe.session.user
	require_capability(user, "count.read")
	require_company(user, company)
	filters = {"company": company}
	if warehouse:
		require_warehouse(user, warehouse)
		filters["warehouse"] = warehouse
	limit = bounded_limit(LIST_LIMIT_DEFAULT)
	rows = frappe.get_all(
		"JIMI Stock Count", filters=filters,
		fields=["name", "warehouse", "observed_at", "status", "reviewer"],
		limit_start=_page(page) * limit, limit=limit + 1, order_by="creation desc",
	)
	has_more = len(rows) > limit
	return {
		"rows": rows[:limit], "total": frappe.db.count("JIMI Stock Count", filters),
		"has_more": has_more, "as_of": frappe.utils.now(), "limit": limit,
	}


@frappe.whitelist()
def count_detail(name):
	doc = frappe.get_doc("JIMI Stock Count", name)
	user = frappe.session.user
	require_capability(user, "count.read")
	require_company(user, doc.company)
	require_warehouse(user, doc.warehouse)
	return {
		"name": doc.name, "company": doc.company, "warehouse": doc.warehouse,
		"observed_at": str(doc.observed_at), "status": doc.status, "reviewer": doc.reviewer,
		"return_reason": doc.return_reason, "reconciliation": doc.reconciliation or None,
		"counts": [
			{"item_code": r.item_code, "counted_qty": r.counted_qty, "uom": r.uom,
			 "system_qty_at_count": r.system_qty_at_count}
			for r in doc.counts
		],
	}


@frappe.whitelist()
def return_count(name, reason=None, expected_modified=None, request_id=None):
	user = frappe.session.user
	if not request_id:
		jimi_error(JimiCodes.VALIDATION, "request_id is required")
	request_id = validate_request_id(request_id)
	doc = frappe.get_doc("JIMI Stock Count", name)
	_count_review_scope(user, doc)
	if expected_modified and str(doc.modified) != str(expected_modified):
		jimi_error(JimiCodes.STALE_REVISION, "count changed since load; reload and retry")
	record, replayed = jimi_requests.claim_or_read_request(
		user, "warehouse.return_count", request_id, company=doc.company,
		payload={"count": name, "reason": reason or ""},
	)
	if replayed:
		if record.status == "Committed":
			return {"doctype": "JIMI Stock Count", "name": name, "status": doc.status, "request_id": request_id}
		return {"doctype": "JIMI Stock Count", "name": None, "request_id": request_id, "pending": True}
	if not reason:
		jimi_error(JimiCodes.VALIDATION, "reason is required to return a count")
	doc.status = "Returned"
	doc.reviewer = user
	doc.return_reason = reason
	doc.save()
	jimi_requests.commit_request(record, "JIMI Stock Count", doc.name)
	return {"doctype": "JIMI Stock Count", "name": name, "status": doc.status, "request_id": request_id}


@frappe.whitelist()
def approve_count(name, expected_modified=None, request_id=None):
	"""Admin review: staleness guard, then one standard submitted reconciliation."""
	user = frappe.session.user
	if not request_id:
		jimi_error(JimiCodes.VALIDATION, "request_id is required")
	request_id = validate_request_id(request_id)
	doc = frappe.get_doc("JIMI Stock Count", name)
	_count_review_scope(user, doc)
	if expected_modified and str(doc.modified) != str(expected_modified):
		jimi_error(JimiCodes.STALE_REVISION, "count changed since load; reload and retry")
	record, replayed = jimi_requests.claim_or_read_request(
		user, "warehouse.approve_count", request_id, company=doc.company, payload={"count": name},
	)
	if replayed:
		if record.status == "Committed":
			return {"doctype": "JIMI Stock Count", "name": name, "reconciliation": doc.reconciliation, "request_id": request_id}
		return {"doctype": "JIMI Stock Count", "name": None, "request_id": request_id, "pending": True}
	for row in doc.counts:
		current = get_stock_balance(row.item_code, doc.warehouse)
		if current != row.system_qty_at_count:
			jimi_error(
				JimiCodes.STALE_REVISION,
				f"count is stale for '{row.item_code}' (system qty changed since counting); recount required",
			)
	purpose_opts = [o for o in (frappe.get_meta("Stock Reconciliation").get_field("purpose").options or "").split("\n") if o]
	purpose = "Stock Reconciliation" if "Stock Reconciliation" in purpose_opts else (purpose_opts[0] if purpose_opts else "Stock Reconciliation")
	warehouse_field = "warehouse" if any(f.fieldname == "warehouse" for f in frappe.get_meta("Stock Reconciliation Item").fields) else None
	recon = frappe.get_doc(
		{
			"doctype": "Stock Reconciliation",
			"company": doc.company,
			"purpose": purpose,
			"posting_date": frappe.utils.today(),
			"posting_time": frappe.utils.nowtime(),
		}
	)
	for row in doc.counts:
		rate_rows = frappe.db.sql(
			"select valuation_rate from `tabStock Ledger Entry` "
			"where item_code=%s and warehouse=%s and is_cancelled=0 "
			"order by posting_date desc, posting_time desc, name desc limit 1",
			(row.item_code, doc.warehouse),
			pluck="valuation_rate",
		)
		current_rate = float(rate_rows[0]) if rate_rows and rate_rows[0] is not None else 0.0
		entry = {
			"item_code": row.item_code,
			"qty": row.counted_qty,
			"valuation_rate": current_rate,
			"allow_zero_valuation_rate": 1 if not current_rate else 0,
		}
		if warehouse_field:
			entry[warehouse_field] = doc.warehouse
		recon.append("items", entry)
	recon.insert()
	recon.submit()
	doc.reconciliation = recon.name
	doc.status = "Approved"
	doc.reviewer = user
	doc.save()
	jimi_requests.commit_request(record, "JIMI Stock Count", doc.name)
	return {"doctype": "JIMI Stock Count", "name": name, "reconciliation": recon.name, "request_id": request_id}
