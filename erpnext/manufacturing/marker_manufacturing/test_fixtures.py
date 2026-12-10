# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Deterministic demo/test catalog for the marker-manufacturing workflows.

Idempotent ``ensure_*`` builders for the Step-02 inventory setup: company,
UOMs, Item Group tree, warehouse tree, color catalog and the demo
component/marker/packaging/set items. Nothing here runs on install — call
the builders explicitly from tests or a development seed script.

Role/permission expectations verified by ``test_inventory_setup`` rely on
the standard ERPNext role matrix: Stock User (receive/transfer via Stock
Entry and Purchase Receipt), Item Manager (edit Items), Manufacturing
roles (production documents); Stock Reconciliation (stock adjustments) is
limited to Stock Manager, so Stock User analytics are excluded from
adjustments. The example names below are configuration, not hard-coded
business logic.
"""

import frappe

TEST_COLOR_COUNT = 24
COLOR_CODE_PREFIX = "JTC"
NEUTRAL_COLOR_CODES = ("JTC-WHT", "JTC-BLK")

WAREHOUSE_NAMES = (
	"Raw Materials",
	"Ink Store",
	"Marker WIP",
	"Finished Markers",
	"Packaging Materials",
	"Set Packing WIP",
	"Finished Goods",
	"Scrap / Rejected",
)

# name -> (parent name, mandatory color on the leaf); parents first.
GROUP_TREE = {
	"Components": (None, 0),
	"Caps": ("Components", 1),
	"Barrels": ("Components", 1),
	"Tips": ("Components", 0),
	"Plugs": ("Components", 0),
	"Ink": ("Components", 1),
	"Individual Markers": (None, 0),
	"Fine Tip Markers": ("Individual Markers", 1),
	"Brush Markers": ("Individual Markers", 1),
	"Dual Tip Markers": ("Individual Markers", 1),
	"Marker Sets": (None, 0),
	"Packaging Materials": (None, 0),
}

FAMILY_ROTATION = ("Red", "Blue", "Green", "Yellow", "Orange", "Purple", "Black", "White")


def ensure_company():
	"""Return an existing company or create the standard test company."""
	companies = frappe.get_all("Company", limit=1, pluck="name")
	if companies:
		return companies[0]

	company = frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": "Jimi Test Manufacturing",
			"abbr": "JTM",
			"country": "India",
			"default_currency": "INR",
			"enable_perpetual_inventory": 1,
		}
	)
	company.insert(ignore_permissions=True)
	return company.name


def ensure_uoms():
	"""Discrete whole-number units for markers/packaging; a measured UOM for ink."""
	for uom_name, whole_number in (("Nos", 1), ("Box", 1), ("Millilitre", 0)):
		if not frappe.db.exists("UOM", uom_name):
			frappe.get_doc(
				{"doctype": "UOM", "uom_name": uom_name, "must_be_whole_number": whole_number}
			).insert(ignore_permissions=True)


def ensure_item_groups():
	"""Create the example Item Group tree with per-leaf color requirements.

	The Item Group tree enforces a single root, so every group hangs off the
	existing (or created) root; stray roots left by earlier runs are moved
	under it.
	"""
	roots = frappe.get_all(
		"Item Group",
		filters={"is_group": 1, "parent_item_group": ""},
		pluck="name",
		order_by="creation",
	)
	root = roots[0] if roots else None
	if not root:
		root = (
			frappe.get_doc(
				{"doctype": "Item Group", "item_group_name": "All Item Groups", "is_group": 1}
			)
			.insert(ignore_permissions=True)
			.name
		)
	for stray in roots[1:]:
		doc = frappe.get_doc("Item Group", stray)
		doc.parent_item_group = root
		doc.save(ignore_permissions=True)

	# Standard demo groups relied on by generic fixtures/tests.
	for standard_group in ("Products", "Services"):
		if not frappe.db.exists("Item Group", standard_group):
			frappe.get_doc(
				{
					"doctype": "Item Group",
					"item_group_name": standard_group,
					"parent_item_group": root,
					"is_group": 0,
				}
			).insert(ignore_permissions=True)

	for group_name, (parent, color_required) in GROUP_TREE.items():
		if frappe.db.exists("Item Group", group_name):
			continue

		has_children = any(p == group_name for p, _ in GROUP_TREE.values())
		frappe.get_doc(
			{
				"doctype": "Item Group",
				"item_group_name": group_name,
				"parent_item_group": parent or root,
				"is_group": 1 if has_children else 0,
				"custom_color_required": color_required,
			}
		).insert(ignore_permissions=True)


def _ensure_color_specification(color_code):
	if frappe.db.exists("Color Specification", color_code):
		return
	frappe.get_doc(
		{
			"doctype": "Color Specification",
			"color_code": color_code,
			"color_name": f"Test Color {color_code}",
			"active": 1,
		}
	).insert(ignore_permissions=True)


def ensure_color_catalog():
	"""Ensure the synthetic color catalog: 24 test colors plus two neutral
	component colors, each mapped on the universal Color attribute.

	Existing attribute values and mappings are never modified; only missing
	values are appended (and unmapped legacy rows are repaired so the
	mandatory-mapping rule stays satisfiable on development sites).
	"""
	test_codes = [f"{COLOR_CODE_PREFIX}-{i:03d}" for i in range(1, TEST_COLOR_COUNT + 1)]
	all_codes = test_codes + list(NEUTRAL_COLOR_CODES)

	for index, color_code in enumerate(test_codes):
		spec_exists = frappe.db.exists("Color Specification", color_code)
		if not spec_exists:
			frappe.get_doc(
				{
					"doctype": "Color Specification",
					"color_code": color_code,
					"color_name": f"Test Color {color_code}",
					"color_family": FAMILY_ROTATION[index % len(FAMILY_ROTATION)],
					"active": 1,
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.set_value("Color Specification", color_code, "active", 1)

	for neutral in NEUTRAL_COLOR_CODES:
		_ensure_color_specification(neutral)

	if frappe.db.exists("Item Attribute", "Color"):
		attribute = frappe.get_doc("Item Attribute", "Color")
	else:
		attribute = frappe.get_doc({"doctype": "Item Attribute", "attribute_name": "Color"})
		attribute.insert(ignore_permissions=True)

	existing_values = {row.attribute_value for row in attribute.item_attribute_values}
	changed = False

	for row in attribute.item_attribute_values:
		if row.custom_color_specification:
			continue
		mapped = frappe.db.get_value(
			"Color Specification", {"name": row.attribute_value, "active": 1}, "name"
		)
		if not mapped:
			_ensure_color_specification(row.attribute_value)
			mapped = row.attribute_value
		row.custom_color_specification = mapped
		changed = True

	for color_code in all_codes:
		if color_code in existing_values:
			continue
		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": color_code,
				"abbr": color_code,
				"custom_color_specification": color_code,
			},
		)
		changed = True

	if changed:
		attribute.save(ignore_permissions=True)


def ensure_warehouses(company):
	"""Create the standard warehouse tree for the company (idempotent)."""
	for warehouse_name in WAREHOUSE_NAMES:
		if frappe.db.exists("Warehouse", {"warehouse_name": warehouse_name, "company": company}):
			continue
		frappe.get_doc(
			{
				"doctype": "Warehouse",
				"warehouse_name": warehouse_name,
				"company": company,
			}
		).insert(ignore_permissions=True)


def ensure_stock_settings():
	"""MVP stock configuration: negative stock stays disabled."""
	settings = frappe.get_single("Stock Settings")
	if settings.allow_negative_stock:
		settings.allow_negative_stock = 0
		settings.save(ignore_permissions=True)


def ensure_manufacturing_defaults(company):
	"""Point the company's manufacturing warehouse defaults at the plan's
	example layout: Raw Materials as the general source, Marker WIP for
	in-process components and Finished Markers for produced individual
	markers. Names are example configuration, not business logic."""
	frappe.db.set_value(
		"Company", company, "default_warehouse", "Raw Materials", update_modified=False
	)
	frappe.db.set_value(
		"Company", company, "default_wip_warehouse", "Marker WIP", update_modified=False
	)
	frappe.db.set_value(
		"Company", company, "default_fg_warehouse", "Finished Markers", update_modified=False
	)


def ensure_supplier():
	if not frappe.db.exists("Supplier", "Jimi Test Supplier"):
		frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": "Jimi Test Supplier"}
		).insert(ignore_permissions=True)
	return "Jimi Test Supplier"


def _ensure_item(data):
	if frappe.db.exists("Item", data["item_code"]):
		return frappe.get_doc("Item", data["item_code"])
	item = frappe.get_doc(data)
	item.insert(ignore_permissions=True)
	return item


def test_color_codes():
	return [f"{COLOR_CODE_PREFIX}-{i:03d}" for i in range(1, TEST_COLOR_COUNT + 1)]


def ensure_catalog(company=None):
	"""Create the demo product catalog: color-variant components/markers,
	common components, 12/18/24 packaging and three concrete set SKUs.

	Illustrative test recipes only; real factory colors and quantities
	require confirmation before production use.
	"""
	templates = {}
	for key, (item_group, stock_uom, role) in {
		"CAP": ("Caps", "Nos", "Component"),
		"INK": ("Ink", "Millilitre", "Component"),
		"MARKER": ("Fine Tip Markers", "Nos", "Marker"),
	}.items():
		templates[key] = _ensure_item(
			{
				"doctype": "Item",
				"item_code": f"TPL-{key}-COLOR",
				"item_name": f"Color {key.title()} Template",
				"item_group": item_group,
				"stock_uom": stock_uom,
				"is_stock_item": 0,
				"has_variants": 1,
				"variant_based_on": "Item Attribute",
				"attributes": [{"attribute": "Color"}],
				"custom_manufacturing_role": role,
			}
		)

	for color_code in test_color_codes():
		for key, (item_group, stock_uom, role) in {
			"CAP": ("Caps", "Nos", "Component"),
			"INK": ("Ink", "Millilitre", "Component"),
			"MARKER": ("Fine Tip Markers", "Nos", "Marker"),
		}.items():
			suffix = "-FINE" if key == "MARKER" else ""
			_ensure_item(
				{
					"doctype": "Item",
					"item_code": f"{key}-{color_code}{suffix}",
					"item_name": f"{key.title()} {color_code}{suffix}",
					"item_group": item_group,
					"stock_uom": stock_uom,
					"is_stock_item": 1,
					"variant_of": templates[key].name,
					"attributes": [{"attribute": "Color", "attribute_value": color_code}],
					"custom_manufacturing_role": role,
				}
			)

	# Common components (white barrel / fine tip / black plug conventions).
	_ensure_item(
		{
			"doctype": "Item",
			"item_code": "BARREL-WHITE",
			"item_name": "Standard White Barrel",
			"item_group": "Barrels",
			"stock_uom": "Nos",
			"is_stock_item": 1,
			"custom_manufacturing_role": "Component",
			"custom_color_specification": "JTC-WHT",
		}
	)
	_ensure_item(
		{
			"doctype": "Item",
			"item_code": "TIP-FINE",
			"item_name": "Fine Tip",
			"item_group": "Tips",
			"stock_uom": "Nos",
			"is_stock_item": 1,
			"custom_manufacturing_role": "Component",
		}
	)
	_ensure_item(
		{
			"doctype": "Item",
			"item_code": "PLUG-BLACK",
			"item_name": "Black Plug",
			"item_group": "Plugs",
			"stock_uom": "Nos",
			"is_stock_item": 1,
			"custom_manufacturing_role": "Component",
			"custom_color_specification": "JTC-BLK",
		}
	)

	# Packaging and concrete set SKUs for the example assortments.
	for size in (12, 18, 24):
		_ensure_item(
			{
				"doctype": "Item",
				"item_code": f"BOX-{size}",
				"item_name": f"Box for {size} markers",
				"item_group": "Packaging Materials",
				"stock_uom": "Nos",
				"is_stock_item": 1,
				"custom_manufacturing_role": "Packaging",
			}
		)
		_ensure_item(
			{
				"doctype": "Item",
				"item_code": f"SET-{size:03d}-CLASSIC",
				"item_name": f"Classic {size}-marker set",
				"item_group": "Marker Sets",
				"stock_uom": "Nos",
				"is_stock_item": 1,
				"custom_manufacturing_role": "Marker Set",
				"custom_set_size": size,
			}
		)


def wh(warehouse_name):
	"""Warehouse docs are named '<name> - <abbr>'; resolve bare names for tests."""
	if not warehouse_name or " - " in warehouse_name:
		return warehouse_name
	company = frappe.get_all("Company", limit=1, pluck="name")[0]
	abbr = frappe.db.get_value("Company", company, "abbr") if frappe.db.has_column("Company", "abbr") else frappe.db.get_value("Company", company, "abbreviation")
	return f"{warehouse_name} - {abbr}" if abbr else warehouse_name


def purge_dangling_color_rows():
	"""Drop Item Attribute Value rows on the shared Color attribute whose Color
	Specification no longer exists (leftovers from earlier test runs)."""
	attribute = frappe.db.get_value("Item Attribute", {"attribute_name": "Color"}, "name")
	if not attribute:
		return
	for code in frappe.get_all(
		"Item Attribute Value",
		filters={
			"parent": attribute,
			"parenttype": "Item Attribute",
			"custom_color_specification": ["is", "set"],
		},
		pluck="custom_color_specification",
	):
		if not frappe.db.exists("Color Specification", code):
			frappe.db.delete(
				"Item Attribute Value",
				{"parent": attribute, "custom_color_specification": code},
			)
