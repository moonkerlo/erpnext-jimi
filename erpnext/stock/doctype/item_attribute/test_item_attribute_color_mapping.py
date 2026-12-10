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
		self.created_uoms = []
		self.unique = _suffix()
		# Purge stale rows on the shared "Color" attribute left by earlier
		# runs (their Color Specifications are long gone) so this run's saves
		# don't validate dangling links.
		shared = frappe.db.get_value("Item Attribute", {"attribute_name": "Color"}, "name")
		if shared:
			for row in frappe.get_all(
				"Item Attribute Value",
				filters={
					"parent": shared,
					"parenttype": "Item Attribute",
					"custom_color_specification": ["is", "set"],
				},
				fields=["name", "custom_color_specification"],
			):
				if not frappe.db.exists("Color Specification", row.custom_color_specification):
					frappe.db.delete("Item Attribute Value", row.name)

	def tearDown(self):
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

		# The shared "Color" attribute survives between tests/runs; drop rows
		# whose Color Specification is gone so later saves don't validate stale
		# links from earlier runs.
		shared = frappe.db.get_value("Item Attribute", {"attribute_name": "Color"}, "name")
		if shared:
			try:
				attribute = frappe.get_doc("Item Attribute", shared)
				keep = [
					row
					for row in attribute.item_attribute_values
					if not row.custom_color_specification
					or frappe.db.exists("Color Specification", row.custom_color_specification)
				]
				if len(keep) != len(attribute.item_attribute_values):
					attribute.item_attribute_values = keep
					attribute.save(ignore_permissions=True)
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
			attribute = frappe.get_doc("Item Attribute", "Color")
			self._ensure_rows_mapped(attribute)
			return attribute

		attribute = frappe.get_doc({"doctype": "Item Attribute", "attribute_name": "Color"})
		attribute.insert(ignore_permissions=True)
		self.created_attributes.append(attribute.name)
		return attribute

	def _ensure_rows_mapped(self, attribute):
		"""Repair Color attribute rows (e.g. from older fixtures) that predate
		the mandatory-mapping rule, so validation failures in a test point at
		the behavior under test rather than at stale fixture state."""
		changed = False
		for row in attribute.item_attribute_values:
			if row.custom_color_specification:
				continue
			name = frappe.db.get_value("Color Specification", {"name": row.attribute_value, "active": 1}, "name")
			if not name:
				name = self._make_spec(row.attribute_value).name
			row.custom_color_specification = name
			changed = True
		if changed:
			attribute.save()

	def _stock_uom(self):
		if not getattr(self, "_uom_name", None):
			name = f"TU{self.unique}"
			frappe.get_doc(
				{"doctype": "UOM", "uom_name": name, "must_be_whole_number": 1}
			).insert(ignore_permissions=True)
			self.created_uoms.append(name)
			self._uom_name = name
		return self._uom_name

	def _make_template_and_variant(self, color_value):
		template = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"TEST-TPL-{self.unique}-{uuid.uuid4().hex[:6].upper()}",
				"item_name": f"Test Template {self.unique}",
				"item_group": "Products",
				"stock_uom": self._stock_uom(),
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
				"item_code": f"TEST-VAR-{self.unique}-{uuid.uuid4().hex[:6].upper()}",
				"item_name": f"Test Variant {self.unique}",
				"item_group": "Products",
				"stock_uom": self._stock_uom(),
				"variant_of": template.name,
				"attributes": [{"attribute": "Color", "attribute_value": color_value}],
			}
		)
		variant.insert(ignore_permissions=True)
		self.created_items.append(variant.name)
		return variant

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

	def test_unmapped_color_value_is_rejected(self):
		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": f"TSC-UNMAPPED-{self.unique}",
				"abbr": f"TSCU{self.unique[:4]}",
			},
		)
		self.assertRaises(frappe.ValidationError, attribute.save)

	def test_mapping_to_nonexistent_specification_fails(self):
		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": f"TSC-MISS-{self.unique}",
				"abbr": f"TSCM{self.unique[:4]}",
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

	def test_non_color_attribute_rejects_color_mappings(self):
		attribute = frappe.get_doc(
			{
				"doctype": "Item Attribute",
				"attribute_name": f"Size-{self.unique}",
				"item_attribute_values": [
					{
						"attribute_value": "M",
						"abbr": "M",
						# Mappings are only allowed on the universal Color attribute.
						"custom_color_specification": "TSC-DOES-NOT-EXIST",
					}
				],
			}
		)
		self.assertRaises(frappe.ValidationError, lambda: attribute.insert(ignore_permissions=True))

	def test_numeric_color_attribute_rejected(self):
		# C03: the universal Color attribute must stay a named-value attribute.
		attribute = self._get_or_create_color_attribute()
		attribute.reload()
		attribute.numeric_values = 1
		attribute.from_range = 1
		attribute.to_range = 10
		attribute.increment = 1
		self.assertRaises(frappe.ValidationError, attribute.save)

	def test_numeric_non_color_attribute_still_works(self):
		# C03: standard numeric attributes keep their ERPNext behaviour.
		attribute = frappe.get_doc(
			{
				"doctype": "Item Attribute",
				"attribute_name": f"NumSize-{self.unique}",
				"numeric_values": 1,
				"from_range": 36,
				"to_range": 46,
				"increment": 1,
			}
		)
		attribute.insert(ignore_permissions=True)
		self.created_attributes.append(attribute.name)
		self.assertFalse(attribute.item_attribute_values)

	def test_used_value_cannot_be_deleted(self):
		# The delete/rename path must not silently drop a color identity in use.
		spec = self._make_spec(f"TSC-DEL-{self.unique}")
		color_value = f"TSCDEL-{self.unique}"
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
		self._make_template_and_variant(color_value)

		attribute.reload()
		attribute.item_attribute_values = [
			row for row in attribute.item_attribute_values if row.attribute_value != color_value
		]
		self.assertRaises(frappe.ValidationError, attribute.save)

	def test_used_mapping_cannot_be_changed_or_cleared(self):
		spec = self._make_spec(f"TSC-USED-{self.unique}")
		other_spec = self._make_spec(f"TSC-USED2-{self.unique}")
		color_value = f"TSCUSED-{self.unique}"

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
		variant = self._make_template_and_variant(color_value)
		self.assertEqual(variant.custom_color_specification, spec.name)

		attribute.reload()
		for row in attribute.item_attribute_values:
			if row.attribute_value == color_value:
				row.custom_color_specification = other_spec.name
		self.assertRaises(frappe.ValidationError, attribute.save)

		attribute.reload()
		for row in attribute.item_attribute_values:
			if row.attribute_value == color_value:
				row.custom_color_specification = None
		self.assertRaises(frappe.ValidationError, attribute.save)

		variant.reload()
		self.assertEqual(variant.custom_color_specification, spec.name)

	def test_unused_mapping_can_be_corrected(self):
		spec = self._make_spec(f"TSC-FREE-{self.unique}")
		other_spec = self._make_spec(f"TSC-FREE2-{self.unique}")
		color_value = f"TSCFREE-{self.unique}"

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

		# No variant uses the value yet: the mapping may be corrected freely.
		attribute.reload()
		for row in attribute.item_attribute_values:
			if row.attribute_value == color_value:
				row.custom_color_specification = other_spec.name
		attribute.save()  # must not raise

		# Clearing the mapping is still rejected: every value must stay mapped.
		attribute.reload()
		for row in attribute.item_attribute_values:
			if row.attribute_value == color_value:
				row.custom_color_specification = None
		self.assertRaises(frappe.ValidationError, attribute.save)
