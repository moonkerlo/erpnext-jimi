# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

import uuid

import frappe

from erpnext.tests.utils import ERPNextTestSuite


def _suffix():
	return uuid.uuid4().hex[:8].upper()


class TestItemAttributeColorMapping(ERPNextTestSuite):
	def setUp(self):
		self.created_specs = []
		self.created_items = []
		self.created_attributes = []
		self.unique = _suffix()

	def tearDown(self):
		for item_name in self.created_items:
			try:
				frappe.delete_doc("Item", item_name, force=True, ignore_permissions=True)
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

	def test_mapping_to_existing_specification_passes(self):
		spec = self._make_spec(f"TSC-MAP-{self.unique}")
		attribute = self._get_or_create_color_attribute()

		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": spec.color_code,
				"abbr": spec.color_code[:6],
				"custom_color_specification": spec.name,
			},
		)
		attribute.save()  # must not raise

	def test_mapping_to_nonexistent_specification_fails(self):
		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": f"TSC-MISS-{self.unique}",
				"abbr": "TSCMS",
				"custom_color_specification": "TSC-DOES-NOT-EXIST",
			},
		)
		self.assertRaises(frappe.ValidationError, attribute.save)

	def test_mapping_to_inactive_specification_fails(self):
		spec = self._make_spec(f"TSC-INACT-{self.unique}", active=0)
		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": spec.color_code,
				"abbr": spec.color_code[:6],
				"custom_color_specification": spec.name,
			},
		)
		self.assertRaises(frappe.ValidationError, attribute.save)

	def test_non_color_attribute_skips_mapping_validation(self):
		attribute = frappe.get_doc(
			{
				"doctype": "Item Attribute",
				"attribute_name": f"Size-{self.unique}",
				"item_attribute_values": [
					{
						"attribute_value": "M",
						"abbr": "M",
						# Bogus link on a non-Color attribute must be ignored.
						"custom_color_specification": "TSC-DOES-NOT-EXIST",
					}
				],
			}
		)
		attribute.insert(ignore_permissions=True)
		self.created_attributes.append(attribute.name)

	def test_variant_sync_updates_derived_fields(self):
		legacy_code = f"TSC-LEG-{self.unique}"
		new_code = f"TSC-NEW-{self.unique}"
		legacy_spec = self._make_spec(legacy_code)
		new_spec = self._make_spec(new_code)

		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{"attribute_value": legacy_code, "abbr": legacy_code[:6]},
		)
		attribute.save()

		template = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"TEST-TPL-{self.unique}",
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
				"item_code": f"TEST-VAR-{self.unique}",
				"item_name": f"Test Variant {self.unique}",
				"item_group": "Products",
				"variant_of": template.name,
				"attributes": [{"attribute": "Color", "attribute_value": legacy_code}],
			}
		)
		variant.insert(ignore_permissions=True)
		self.created_items.append(variant.name)

		# Legacy resolution: derived fields follow the legacy code.
		self.assertEqual(variant.custom_color_specification, legacy_spec.name)

		# Remap the value and save; sync refreshes the variant's derived fields.
		attribute.reload()
		for row in attribute.item_attribute_values:
			if row.attribute_value == legacy_code:
				row.custom_color_specification = new_spec.name
		attribute.save()

		variant.reload()
		self.assertEqual(variant.custom_color_specification, new_spec.name)
		self.assertEqual(variant.custom_color_code, new_spec.color_code)