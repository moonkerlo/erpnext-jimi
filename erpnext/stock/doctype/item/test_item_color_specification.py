# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

import uuid

import frappe

from erpnext.manufacturing.marker_manufacturing import test_fixtures

from erpnext.tests.utils import ERPNextTestSuite


def _suffix():
	return uuid.uuid4().hex[:8].upper()


class TestItemColorSpecification(ERPNextTestSuite):
	def setUp(self):
		self.created_specs = []
		self.created_items = []
		self.created_attributes = []
		self.created_groups = []
		self.created_uoms = []
		self.unique = _suffix()
		test_fixtures.purge_dangling_color_rows()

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
			name = frappe.db.get_value(
				"Color Specification", {"name": row.attribute_value, "active": 1}, "name"
			)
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

	def _make_variant(self, attribute, color_value, item_code):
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
				"item_code": item_code,
				"item_name": item_code,
				"item_group": "Products",
				"stock_uom": self._stock_uom(),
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

	def test_unmapped_color_value_has_no_fallback(self):
		# Greenfield rule: the legacy direct-name fallback is gone; an unmapped
		# value can no longer be saved on the attribute at all.
		spec = self._make_spec(f"TSCLGY-{self.unique}")
		color_value = spec.color_code  # legacy convention: value doubles as the code

		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{"attribute_value": color_value, "abbr": color_value[:6]},
		)
		self.assertRaises(frappe.ValidationError, attribute.save)

		# And the resolver itself rejects unknown/unmapped values without a fallback.
		from erpnext.stock.doctype.item.item import get_color_specification_for_value

		with self.assertRaises(frappe.ValidationError):
			get_color_specification_for_value(f"TSC-UNKNOWN-{self.unique}")

	def test_inactive_mapped_specification_rejected(self):
		# Per the review checklist: map an active specification, deactivate it,
		# then assert that new variant creation fails.
		spec = self._make_spec(f"TSCINACT-{self.unique}")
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

		spec.reload()
		spec.active = 0
		spec.save(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			self._make_variant(attribute, color_value, f"TEST-IA-{self.unique}")

		# Unrelated saves must not be blocked by the inactive mapping.
		other_spec = self._make_spec(f"TSCIA2-{self.unique}")
		other_value = f"TSCIA2-{self.unique}"
		attribute.reload()
		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": other_value,
				"abbr": other_value[:6],
				"custom_color_specification": other_spec.name,
			},
		)
		attribute.save()  # must not raise

	def test_standalone_item_with_manual_color_specification(self):
		spec = self._make_spec(f"TSCMAN-{self.unique}")
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"TEST-MAN-{self.unique}",
				"item_name": f"Manual Color Item {self.unique}",
				"item_group": "Products",
				"is_stock_item": 1,
				"stock_uom": self._stock_uom(),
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
				"item_group_name": f"TEST-GRP-{self.unique}",
				"parent_item_group": frappe.db.get_value(
					"Item Group", {"is_group": 1, "parent_item_group": ""}, "name"
				),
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
				"stock_uom": self._stock_uom(),
			}
		)
		self.assertRaises(frappe.ValidationError, lambda: item.insert(ignore_permissions=True))