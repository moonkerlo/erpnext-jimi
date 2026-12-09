# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Backfill custom_color_specification on the universal Color Item Attribute.

Matches each existing attribute value against an active Color Specification
by document name (autoname: color_code). Values with a single unambiguous
match are linked automatically; anything else aborts the patch with a list
of values that must be mapped or removed manually (the Color attribute now
requires every value to carry an explicit mapping).

Idempotent: values that are already mapped are skipped, so running the patch
twice makes no duplicate or destructive changes.
"""

import frappe


def execute():
	if not frappe.db.exists("Item Attribute", "Color"):
		return

	doc = frappe.get_doc("Item Attribute", "Color")
	mapped = []
	unmatched = []

	for row in doc.item_attribute_values:
		if row.custom_color_specification:
			continue

		specification_name = frappe.db.get_value(
			"Color Specification", {"name": row.attribute_value, "active": 1}, "name"
		)
		if not specification_name:
			# Fall back to an explicit color_code match in case the document
			# name and code ever diverge.
			specification_name = frappe.db.get_value(
				"Color Specification", {"color_code": row.attribute_value, "active": 1}, "name"
			)

		if specification_name:
			row.custom_color_specification = specification_name
			mapped.append(row.attribute_value)
		else:
			unmatched.append(row.attribute_value)

	if unmatched:
		frappe.throw(
			"Color attribute value(s) have no unambiguous active Color Specification match "
			"and must be mapped manually or removed before the Color attribute can be saved: "
			f"{', '.join(unmatched)}"
		)

	if mapped:
		# Derived Item color fields are refreshed below for existing variants.
		doc.save()

	_reconcile_existing_variants(doc)

	if mapped:
		print(f"Linked {len(mapped)} Color attribute value(s): {', '.join(mapped)}")


def _reconcile_existing_variants(doc):
	"""Refresh derived color fields on variants that already use Color values.

	Derived custom fields only; stock, ledger and valuation are untouched.
	"""
	for row in doc.item_attribute_values:
		specification_name = row.custom_color_specification
		if not specification_name:
			continue

		specification = frappe.db.get_value(
			"Color Specification",
			specification_name,
			["name", "color_code", "color_family"],
			as_dict=True,
		)
		if not specification:
			continue

		variants = frappe.get_all(
			"Item Variant Attribute",
			filters={"attribute": "Color", "attribute_value": row.attribute_value},
			pluck="parent",
		)
		for variant_name in variants:
			if not frappe.db.exists("Item", variant_name):
				continue
			frappe.db.set_value(
				"Item",
				variant_name,
				{
					"custom_color_specification": specification.name,
					"custom_color_code": specification.color_code,
					"custom_color_family": specification.color_family,
				},
				update_modified=False,
			)
			frappe.clear_document_cache("Item", variant_name)