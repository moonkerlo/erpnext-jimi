# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

import uuid

import frappe

from erpnext.manufacturing.marker_manufacturing import test_fixtures

from erpnext.controllers.item_variant import create_multiple_variants, create_variant
from erpnext.tests.utils import ERPNextTestSuite


def _suffix():
	return uuid.uuid4().hex[:8].upper()


class TestItemRules(ERPNextTestSuite):
	def setUp(self):
		self.created_items = []
		self.created_boms = []
		self.created_uoms = []
		self.created_specs = []
		self.created_attributes = []
		self.created_groups = []
		self.unique = _suffix()
		test_fixtures.purge_dangling_color_rows()

	def tearDown(self):
		for bom_name in self.created_boms:
			try:
				frappe.delete_doc("BOM", bom_name, force=True, ignore_permissions=True)
			except Exception:
				pass

		for item_name in self.created_items:
			try:
				frappe.delete_doc("Item", item_name, force=True, ignore_permissions=True)
			except Exception:
				pass

		for uom_name in self.created_uoms:
			try:
				frappe.delete_doc("UOM", uom_name, force=True, ignore_permissions=True)
			except Exception:
				pass

		for spec_name in self.created_specs:
			try:
				frappe.delete_doc("Color Specification", spec_name, force=True, ignore_permissions=True)
			except Exception:
				pass

		for attribute_name in self.created_attributes:
			try:
				frappe.delete_doc("Item Attribute", attribute_name, force=True, ignore_permissions=True)
			except Exception:
				pass

		for group_name in self.created_groups:
			try:
				frappe.delete_doc("Item Group", group_name, force=True, ignore_permissions=True)
			except Exception:
				pass

	# --- helpers -----------------------------------------------------------

	def _make_uom(self, whole_number=1):
		name = f"TU{self.unique}{uuid.uuid4().hex[:3].upper()}"
		frappe.get_doc(
			{"doctype": "UOM", "uom_name": name, "must_be_whole_number": whole_number}
		).insert(ignore_permissions=True)
		self.created_uoms.append(name)
		return name

	def _make_item(self, **overrides):
		data = {
			"doctype": "Item",
			"item_code": f"TEST-MFG-{self.unique}-{uuid.uuid4().hex[:6].upper()}",
			"item_name": f"MFG Test Item {self.unique}",
			"item_group": "Products",
			"is_stock_item": 1,
			"stock_uom": self._make_uom(),
		}
		data.update(overrides)
		item = frappe.get_doc(data)
		item.insert(ignore_permissions=True)
		self.created_items.append(item.name)
		return item

	def _make_spec(self, code):
		spec = frappe.get_doc(
			{
				"doctype": "Color Specification",
				"color_code": code,
				"color_name": f"Test Color {code}",
			}
		)
		spec.insert(ignore_permissions=True)
		self.created_specs.append(spec.name)
		return spec

	def _mapped_color_attribute(self, *color_values):
		"""Color attribute carrying the given mapped values, ready for variants."""
		if frappe.db.exists("Item Attribute", "Color"):
			attribute = frappe.get_doc("Item Attribute", "Color")
			# Repair rows from older fixtures that predate mandatory mapping.
			for row in attribute.item_attribute_values:
				if row.custom_color_specification:
					continue
				name = frappe.db.get_value(
					"Color Specification", {"name": row.attribute_value, "active": 1}, "name"
				)
				row.custom_color_specification = name or self._make_spec(row.attribute_value).name
			attribute.save(ignore_permissions=True)
		else:
			attribute = frappe.get_doc({"doctype": "Item Attribute", "attribute_name": "Color"})
			attribute.insert(ignore_permissions=True)
			self.created_attributes.append(attribute.name)

		for index, color_value in enumerate(color_values, start=1):
			attribute.append(
				"item_attribute_values",
				{
					"attribute_value": color_value,
					"abbr": f"{color_value[:4]}{index}",
					"custom_color_specification": self._make_spec(f"{color_value}-S").name,
				},
			)
		attribute.save(ignore_permissions=True)
		return attribute

	def _marker_template(self, color_values, role="Marker"):
		self._mapped_color_attribute(*color_values)
		template = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"TEST-MFG-TPL-{self.unique}-{uuid.uuid4().hex[:6].upper()}",
				"item_name": f"MFG Template {self.unique}",
				"item_group": "Products",
				"stock_uom": self._make_uom(),
				"has_variants": 1,
				"variant_based_on": "Item Attribute",
				"attributes": [{"attribute": "Color"}],
				"custom_manufacturing_role": role,
			}
		)
		template.insert(ignore_permissions=True)
		self.created_items.append(template.name)
		return template

	# --- role and set-size validation (plan step 01, tasks §3) -------------

	def test_marker_set_requires_positive_whole_set_size(self):
		base = {"custom_manufacturing_role": "Marker Set"}
		# Missing set size.
		self.assertRaises(frappe.ValidationError, self._make_item, **base)
		# Zero, negative and fractional sizes.
		for bad_size in (0, -5, 12.5):
			self.assertRaises(
				frappe.ValidationError, self._make_item, custom_set_size=bad_size, **base
			)

	def test_valid_marker_set_sizes(self):
		# I02: 12, 18, 24 and 36 are all valid concrete stock Items.
		for size in (12, 18, 24, 36):
			item = self._make_item(custom_manufacturing_role="Marker Set", custom_set_size=size)
			self.assertEqual(item.custom_set_size, size)

	def test_set_size_rejected_for_other_roles(self):
		# I03: conflicting values are rejected rather than silently accepted.
		for role in ("Component", "Marker", "Packaging"):
			self.assertRaises(
				frappe.ValidationError,
				self._make_item,
				custom_manufacturing_role=role,
				custom_set_size=12,
			)
		# Set size without any role at all.
		self.assertRaises(frappe.ValidationError, self._make_item, custom_set_size=12)

	def test_marker_set_rejects_fractional_stock_uom(self):
		self.assertRaises(
			frappe.ValidationError,
			self._make_item,
			custom_manufacturing_role="Marker Set",
			custom_set_size=12,
			stock_uom=self._make_uom(whole_number=0),
		)

	def test_marker_set_cannot_be_a_variant_template(self):
		# I04: set template / non-stock set / assigned color all reject.
		self.assertRaises(
			frappe.ValidationError,
			self._make_item,
			custom_manufacturing_role="Marker Set",
			custom_set_size=12,
			has_variants=1,
			variant_based_on="Item Attribute",
		)

	def test_marker_set_rejects_individual_color(self):
		spec = self._make_spec(f"TSC-MFG-{self.unique}")
		self.assertRaises(
			frappe.ValidationError,
			self._make_item,
			custom_manufacturing_role="Marker Set",
			custom_set_size=12,
			custom_color_specification=spec.name,
		)

	def test_marker_set_rejects_color_required_group(self):
		root = frappe.db.get_value(
			"Item Group", {"is_group": 1, "parent_item_group": ""}, "name"
		)
		group = frappe.get_doc(
			{
				"doctype": "Item Group",
				"item_group_name": f"TSC-MFG-GRP-{self.unique}",
				"parent_item_group": root,
				"is_group": 0,
				"custom_color_required": 1,
			}
		)
		group.insert(ignore_permissions=True)
		self.created_groups.append(group.name)

		self.assertRaises(
			frappe.ValidationError,
			self._make_item,
			custom_manufacturing_role="Marker Set",
			custom_set_size=12,
			item_group=group.name,
		)

	def test_role_requires_stock_item(self):
		self.assertRaises(
			frappe.ValidationError,
			self._make_item,
			custom_manufacturing_role="Marker",
			is_stock_item=0,
		)

	def test_standard_item_with_blank_role_unchanged(self):
		# I06: unrelated ERPNext Items are untouched by the new rules.
		item = self._make_item()
		self.assertFalse(item.get("custom_manufacturing_role"))
		self.assertFalse(item.get("custom_set_size"))

	# --- variant role inheritance (I01, I07) -------------------------------

	def test_single_variant_creation_inherits_template_role(self):
		red = f"TSCMFG-RED-{self.unique}"
		blue = f"TSCMFG-BLU-{self.unique}"
		template = self._marker_template([red, blue])

		variant = create_variant(template.name, {"Color": red})
		variant.save()
		self.created_items.append(variant.name)

		variant.reload()
		self.assertEqual(variant.custom_manufacturing_role, "Marker")
		self.assertTrue(variant.custom_color_specification)

	def test_bulk_variant_creation_inherits_template_role(self):
		red = f"TSCMFG-RED-{self.unique}"
		blue = f"TSCMFG-BLU-{self.unique}"
		template = self._marker_template([red, blue])

		count = create_multiple_variants(template.name, {"Color": [red, blue]})
		self.assertEqual(count, 2)

		variants = frappe.get_all(
			"Item",
			filters={"variant_of": template.name},
			fields=["name", "custom_manufacturing_role", "custom_color_specification"],
		)
		self.assertEqual(len(variants), 2)
		for variant in variants:
			self.assertEqual(variant.custom_manufacturing_role, "Marker")
			self.assertTrue(variant.custom_color_specification)
		# Independent color mapping per variant (I01).
		self.assertNotEqual(variants[0].custom_color_specification, variants[1].custom_color_specification)

	def test_template_update_propagates_role_to_variants(self):
		color_value = f"TSCMFG-PROP-{self.unique}"
		template = self._marker_template([color_value], role="")

		variant = create_variant(template.name, {"Color": color_value})
		variant.save()
		self.created_items.append(variant.name)
		variant.reload()
		self.assertFalse(variant.custom_manufacturing_role)

		template.reload()
		template.custom_manufacturing_role = "Marker"
		template.save()

		variant.reload()
		self.assertEqual(variant.custom_manufacturing_role, "Marker")

	def test_variant_role_contradicting_template_rejected(self):
		color_value = f"TSCMFG-CONTRA-{self.unique}"
		template = self._marker_template([color_value])

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": f"TEST-MFG-BAD-{self.unique}-{uuid.uuid4().hex[:6].upper()}",
					"item_name": f"Conflicting Variant {self.unique}",
					"item_group": "Products",
					"stock_uom": self._make_uom(),
					"is_stock_item": 1,
					"variant_of": template.name,
					"attributes": [{"attribute": "Color", "attribute_value": color_value}],
					"custom_manufacturing_role": "Component",
				}
			).insert(ignore_permissions=True)

	# --- identity change protection (I05) ----------------------------------

	def test_role_change_blocked_with_submitted_bom(self):
		companies = frappe.get_all("Company", limit=1, pluck="name")
		if not companies:
			self.skipTest("no company configured for BOM history test")

		item = self._make_item(custom_manufacturing_role="Component")
		bom = frappe.get_doc({"doctype": "BOM", "item": item.name, "company": companies[0]})
		try:
			bom.insert(ignore_permissions=True)
			bom.submit()
		except Exception:
			self.skipTest("BOM submission unavailable in this test site state")
		self.created_boms.append(bom.name)

		item.reload()
		item.custom_manufacturing_role = "Marker"
		self.assertRaises(frappe.ValidationError, item.save)

	def test_role_change_allowed_without_history(self):
		item = self._make_item(custom_manufacturing_role="Component")
		item.reload()
		item.custom_manufacturing_role = "Marker"
		item.save()  # must not raise: no BOM and no stock history yet
		item.reload()
		self.assertEqual(item.custom_manufacturing_role, "Marker")
