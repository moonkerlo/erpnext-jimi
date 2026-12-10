# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""Catalog API (Step 04 §2): concrete item search, colors, admin master data.

Reads are open to all authenticated users (scoped where noted); writes require
the frozen ``master.manage`` capability and an explicit per-entity field
allowlist. No arbitrary doctype writes, no fake data.
"""

import frappe
from frappe import _
from frappe.query_builder import DocType
from frappe.query_builder import functions

from ..common.contracts import LIST_LIMIT_DEFAULT, bounded_limit
from ..common.errors import JimiCodes, jimi_error
from ..security import requests as jimi_requests
from ..security.capabilities import require_capability

ENTITY_ALLOWLIST = {
	"Color Specification": ["color_code", "color_name", "short_code", "display_color", "pantone"],
	"Item Attribute": ["attribute_name"],
	"Item": [
		"item_name", "item_group", "stock_uom", "disabled",
		"custom_manufacturing_role", "custom_set_size",
		"custom_color_code", "custom_color_family", "custom_color_specification",
	],
	"Item Group": ["item_group_name", "parent_item_group", "disabled"],
}


def _page(page):
	try:
		page = max(0, int(page))
	except (TypeError, ValueError):
		page = 0
	return page


def _paged_query(doctype, filters, fields, page):
	limit = bounded_limit(LIST_LIMIT_DEFAULT)
	start = _page(page) * limit
	rows = frappe.get_all(doctype, filters=filters, fields=fields, limit_start=start, limit=limit + 1, order_by="name asc")
	has_more = len(rows) > limit
	return rows[:limit], has_more


@frappe.whitelist()
def search_items(q=None, role=None, group=None, color=None, page=0):
	"""Concrete (non-template) items with role/color metadata. GET, no writes."""
	Item = DocType("Item")
	constraints = [Item.disabled == 0, Item.has_variants == 0]
	if role:
		constraints.append(Item.custom_manufacturing_role == role)
	if group:
		constraints.append(Item.item_group == group)
	if color:
		constraints.append(Item.custom_color_code == color)
	if q:
		like = f"%{q}%"
		constraints.append(Item.name.like(like) | Item.item_name.like(like))
	limit = bounded_limit(LIST_LIMIT_DEFAULT)
	base = frappe.qb.from_(Item).where(constraints[0])
	for c in constraints[1:]:
		base = base.where(c)
	total = base.select(functions.Count("*")).run()[0][0]
	rows = (
		base.select(Item.name, Item.item_name, Item.stock_uom, Item.item_group,
					Item.custom_manufacturing_role, Item.custom_color_code, Item.custom_color_family)
		.orderby(Item.name).limit(limit).offset(_page(page) * limit).run(as_dict=True)
	)
	for r in rows:
		r["item_code"] = r.pop("name")
	return {"rows": rows, "total": total, "has_more": (_page(page) + 1) * limit < total,
			"as_of": frappe.utils.now(), "limit": limit}


@frappe.whitelist()
def list_colors(q=None, active=None, page=0):
	"""Color Specification catalog rows (code/name/swatch)."""
	filters = {}
	if q:
		filters["color_name"] = ("like", f"%{q}%")
	if active not in (None, "", "0", "false", "False"):
		filters["disabled"] = 0
	rows, has_more = _paged_query(
		"Color Specification", filters,
		["name", "color_code", "color_name", "display_color", "pantone"], page,
	)
	for r in rows:
		r["swatch"] = r.pop("display_color", None)
	return {"rows": rows, "total": frappe.db.count("Color Specification", filters),
			"has_more": has_more, "as_of": frappe.utils.now(), "limit": bounded_limit(LIST_LIMIT_DEFAULT)}


@frappe.whitelist()
def item_detail(item_code):
	"""Allowed fields plus variant relationships for one concrete item."""
	doc = frappe.get_doc("Item", item_code)
	data = {
		f: doc.get(f) for f in (
			"item_code", "item_name", "description", "item_group", "stock_uom",
			"disabled", "has_variants", "variant_of", "image",
			"custom_manufacturing_role", "custom_set_size",
			"custom_color_code", "custom_color_family", "custom_color_specification",
		)
	}
	if doc.variant_of:
		data["template_name"] = frappe.db.get_value("Item", doc.variant_of, "item_name")
	else:
		data["variants"] = frappe.get_all(
			"Item", filters={"variant_of": item_code, "disabled": 0},
			fields=["name", "item_name"], limit_page_length=100,
		)
	return data


@frappe.whitelist()
def admin_list(entity, filters=None, page=0):
	if entity not in ENTITY_ALLOWLIST:
		jimi_error(JimiCodes.VALIDATION, f"entity '{entity}' is not allowlisted for admin access")
	allowed = ENTITY_ALLOWLIST[entity]
	filters = dict(filters or {})
	safe = {k: v for k, v in filters.items() if k in allowed}
	rows, has_more = _paged_query(entity, safe, allowed + (["name"] if entity != "Item" else ["name"]), page)
	return {"rows": rows, "total": frappe.db.count(entity, safe), "has_more": has_more,
			"as_of": frappe.utils.now(), "limit": bounded_limit(LIST_LIMIT_DEFAULT)}


@frappe.whitelist()
def admin_detail(entity, name):
	if entity not in ENTITY_ALLOWLIST:
		jimi_error(JimiCodes.VALIDATION, f"entity '{entity}' is not allowlisted for admin access")
	doc = frappe.get_doc(entity, name)
	data = {f: doc.get(f) for f in ENTITY_ALLOWLIST[entity]}
	data["name"] = doc.name
	return data


@frappe.whitelist()
def admin_save(entity, name=None, fields=None, expected_modified=None):
	require_capability(frappe.session.user, "master.manage")
	if entity not in ENTITY_ALLOWLIST:
		jimi_error(JimiCodes.VALIDATION, f"entity '{entity}' is not allowlisted for admin access")
	allowed = ENTITY_ALLOWLIST[entity]
	fields = dict(fields or {})
	unknown = set(fields) - set(allowed)
	if unknown:
		jimi_error(JimiCodes.VALIDATION, f"fields not allowed for {entity}: {','.join(sorted(unknown))}")
	if name:
		doc = frappe.get_doc(entity, name)
		if expected_modified and str(doc.modified) != str(expected_modified):
			jimi_error(JimiCodes.STALE_REVISION, "record changed since load; reload and retry")
	else:
		if entity == "Item" and not fields.get("item_code"):
			jimi_error(JimiCodes.VALIDATION, "item_code is required to create an item")
		doc = frappe.get_doc({"doctype": entity, **fields})
	for key, value in fields.items():
		doc.set(key, value)
	doc.save()
	return {"doctype": entity, "name": doc.name, "modified": str(doc.modified)}


@frappe.whitelist()
def create_variant(template, attributes, request_id):
	"""Idempotent variant creation (Step 04: request_id keyed)."""
	require_capability(frappe.session.user, "master.manage")
	if not isinstance(attributes, list) or not attributes:
		jimi_error(JimiCodes.VALIDATION, "attributes must be a non-empty list of {attribute, attribute_value}")
	tpl = frappe.get_doc("Item", template)
	if not tpl.has_variants:
		jimi_error(JimiCodes.VALIDATION, "template item does not allow variants")
	codes = []
	for entry in attributes:
		abbr = frappe.db.get_value(
			"Item Attribute Value",
			{"parent": entry.get("attribute"), "attribute_value": entry.get("attribute_value")},
			"abbr",
		)
		if not abbr:
			jimi_error(JimiCodes.VALIDATION, f"unknown attribute value: {entry}")
		codes.append(str(abbr))
	item_code = "_".join([tpl.name.replace(" ", ""), *codes]).upper()[:140]
	if frappe.db.exists("Item", item_code):
		jimi_error(JimiCodes.VALIDATION, f"variant already exists: {item_code}")
	record, replayed = jimi_requests.claim_or_read_request(
		frappe.session.user, "catalog.create_variant", request_id,
		company=frappe.db.get_default("Company"),
		payload={"template": template, "attributes": attributes},
	)
	if replayed and record.status == "Committed":
		return {"doctype": "Item", "name": record.result_name, "request_id": request_id}
	if replayed:
		return {"doctype": "Item", "name": None, "request_id": request_id, "pending": True}
	variant = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": item_code,
			"item_name": f"{tpl.item_name} {item_code}",
			"item_group": tpl.item_group,
			"stock_uom": tpl.stock_uom,
			"variant_of": tpl.name,
			"attributes": attributes,
			"description": tpl.description,
			"custom_manufacturing_role": tpl.custom_manufacturing_role,
		}
	)
	variant.insert()
	jimi_requests.commit_request(record, "Item", variant.name)
	return {"doctype": "Item", "name": variant.name, "request_id": request_id}
