# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

import uuid

import frappe

from erpnext.tests.utils import ERPNextTestSuite


def _suffix():
	return uuid.uuid4().hex[:8].upper()


class TestItemColorSpecification(ERPNextTestSuite):
	def setUp(self):
		self.created_specs = []
		self.created_items = []
		self.created_attributes = []
		self.created_groups = []
		self.unique = _suffix()

	def tearDown(self):
		for item_name in self.created_items:
			try:
				frappe.delete_doc("Item", item_name, force=True, ignore_permissions=True)
			except Exception:
				pass

		for group_name in self.created_groups:
			try:
				frappe.delete_doc("Item Group", group_name, force=True, ignore_permissions=True)
			except Exception:
				pass

		for attribute_name in self.created_attributes:
			try:
				frappe.delete_doc("Item Attribute", attribute_name, force=True, ignore_permissions=True)
			except Exception:
				pass

		for spec_name in self.created_specs:
			try:
				frappe.delete_doc("Color Specification", spec_name, force=True, ignore_permissions=True)
			except Exception:
				pass

	def _make_spec(self, code, active=1):
		spec = frappe.get_doc(
			{
				"doctype": "Color Specification",
				"color_code": code,
				"color_name": f"Test Color {code}",
				"active": active,
			}
		)
		spec.insert(ignore_permissions=True)
		self.created_specs.append(spec.name)
		return spec

	def _get_or_create_color_attribute(self):
		if frappe.db.exists("Item Attribute", "Color"):
			return frappe.get_doc("Item Attribute", "Color")

		attribute = frappe.get_doc({"doctype": "Item Attribute", "attribute_name": "Color"})
		attribute.insert(ignore_permissions=True)
		self.created_attributes.append(attribute.name)
		return attribute

	def _make_variant(self, attribute, color_value, item_code):
		template = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"TEST-TPL-{self.unique}-{uuid.uuid4().hex[:6].upper()}",
				"item_name": f"Test Template {self.unique}",
				"item_group": "Products",
				"has_variants": 1,
				"variant_based_on": "Item Attribute",
				"attributes": [{"attribute": "Color"}],
			}
		)
		template.insert(ignore_permissions=True)
		self.created_items.append(template.name)

		variant = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_name": item_code,
				"item_group": "Products",
				"variant_of": template.name,
				"attributes": [{"attribute": "Color", "attribute_value": color_value}],
			}
		)
		variant.insert(ignore_permissions=True)
		self.created_items.append(variant.name)
		return variant

	def test_variant_resolves_mapped_specification(self):
		# The attribute value deliberately differs from the specification name
		# to prove resolution goes through the mapping, not the legacy lookup.
		spec = self._make_spec(f"TSCSPEC-{self.unique}")
		color_value = f"TSCVAL-{self.unique}"

		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": color_value,
				"abbr": color_value[:6],
				"custom_color_specification": spec.name,
			},
		)
		attribute.save()

		variant = self._make_variant(attribute, color_value, f"TEST-CAP-{self.unique}")
		self.assertEqual(variant.custom_color_specification, spec.name)
		self.assertEqual(variant.custom_color_code, spec.color_code)
		self.assertEqual(variant.custom_color_family, spec.color_family)

	def test_one_specification_can_be_reused_across_items(self):
		spec = self._make_spec(f"TSCREUSE-{self.unique}")
		color_value = f"TSCRV-{self.unique}"

		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": color_value,
				"abbr": color_value[:6],
				"custom_color_specification": spec.name,
			},
		)
		attribute.save()

		first = self._make_variant(attribute, color_value, f"TEST-A-{self.unique}")
		second = self._make_variant(attribute, color_value, f"TEST-B-{self.unique}")
		self.assertEqual(first.custom_color_specification, second.custom_color_specification)
		self.assertNotEqual(first.name, second.name)

	def test_legacy_fallback_when_unmapped(self):
		spec = self._make_spec(f"TSCLGY-{self.unique}")
		color_value = spec.color_code  # legacy convention: value doubles as the code

		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{"attribute_value": color_value, "abbr": color_value[:6]},
		)
		attribute.save()

		variant = self._make_variant(attribute, color_value, f"TEST-LG-{self.unique}")
		self.assertEqual(variant.custom_color_specification, spec.name)
		self.assertTrue(
			frappe.db.exists(
				"Error Log",
				{"title": "Unmapped Color attribute value used legacy Color Specification lookup"},
			),
			"Legacy fallback use should be logged for later migration cleanup",
		)

	def test_unknown_color_value_throws(self):
		attribute = self._get_or_create_color_attribute()
		color_value = f"TSCUNK-{self.unique}"
		attribute.append(
			"item_attribute_values",
			{"attribute_value": color_value, "abbr": color_value[:6]},
		)
		attribute.save()

		with self.assertRaises(frappe.ValidationError):
			self._make_variant(attribute, color_value, f"TEST-UK-{self.unique}")

	def test_inactive_mapped_specification_rejected(self):
		spec = self._make_spec(f"TSCINACT-{self.unique}", active=0)
		color_value = f"TSCIA-{self.unique}"
		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": color_value,
				"abbr": color_value[:6],
				"custom_color_specification": spec.name,
			},
		)
		attribute.save()

		with self.assertRaises(frappe.ValidationError):
			self._make_variant(attribute, color_value, f"TEST-IA-{self.unique}")

	def test_standalone_item_with_manual_color_specification(self):
		spec = self._make_spec(f"TSCMAN-{self.unique}")
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"TEST-MAN-{self.unique}",
				"item_name": f"Manual Color Item {self.unique}",
				"item_group": "Products",
				"is_stock_item": 1,
				"custom_color_specification": spec.name,
			}
		)
		item.insert(ignore_permissions=True)
		self.created_items.append(item.name)
		self.assertEqual(item.custom_color_specification, spec.name)

	def test_item_group_color_remains_mandatory(self):
		group = frappe.get_doc(
			{
				"doctype": "Item Group",
				"group_name": f"TEST-GRP-{self.unique}",
				"is_group": 0,
				"custom_color_required": 1,
			}
		)
		group.insert(ignore_permissions=True)
		self.created_groups.append(group.name)

		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"TEST-NOCOLOR-{self.unique}",
				"item_name": f"No Color Item {self.unique}",
				"item_group": group.name,
				"is_stock_item": 1,
			}
		)
		self.assertRaises(frappe.ValidationError, lambda: item.insert(ignore_permissions=True))