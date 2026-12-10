# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

import uuid

import frappe

from erpnext.manufacturing.marker_manufacturing import test_fixtures

from erpnext.tests.utils import ERPNextTestSuite


def _suffix():
	return uuid.uuid4().hex[:8].upper()


class TestColorSpecification(ERPNextTestSuite):
	def setUp(self):
		self.created_specs = []
		self.created_items = []
		self.created_attributes = []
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

	def _stock_uom(self):
		if not getattr(self, "_uom_name", None):
			name = f"TU{self.unique}"
			frappe.get_doc(
				{"doctype": "UOM", "uom_name": name, "must_be_whole_number": 1}
			).insert(ignore_permissions=True)
			self.created_uoms.append(name)
			self._uom_name = name
		return self._uom_name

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
				spec = self._make_spec(row.attribute_value)
				name = spec.name
			row.custom_color_specification = name
			changed = True
		if changed:
			attribute.save()

	def test_used_color_code_cannot_be_changed(self):
		# An Item references the specification directly.
		spec = self._make_spec(f"TSC-ID-{self.unique}")
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"TEST-ID-{self.unique}",
				"item_name": f"Identity Test Item {self.unique}",
				"item_group": "Products",
				"is_stock_item": 1,
				"stock_uom": self._stock_uom(),
				"custom_color_specification": spec.name,
			}
		)
		item.insert(ignore_permissions=True)
		self.created_items.append(item.name)

		spec.reload()
		spec.color_code = f"TSC-ID-NEW-{self.unique}"
		self.assertRaises(frappe.ValidationError, spec.save)
		self.assertTrue(frappe.db.exists("Color Specification", f"TSC-ID-{self.unique}"))

	def test_mapped_color_code_cannot_be_changed(self):
		# A Color attribute value mapping also marks the specification as used.
		spec = self._make_spec(f"TSC-MP-{self.unique}")
		color_value = f"TSCMPV-{self.unique}"

		attribute = self._get_or_create_color_attribute()
		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": color_value,
				"abbr": color_value[:6],
				"custom_color_specification": spec.name,
			},
		)
		attribute.save(ignore_permissions=True)

		spec.reload()
		spec.color_code = f"TSC-MP-NEW-{self.unique}"
		self.assertRaises(frappe.ValidationError, spec.save)

	def test_descriptive_metadata_stays_editable_when_used(self):
		spec = self._make_spec(f"TSC-DM-{self.unique}")
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"TEST-DM-{self.unique}",
				"item_name": f"Metadata Test Item {self.unique}",
				"item_group": "Products",
				"is_stock_item": 1,
				"stock_uom": self._stock_uom(),
				"custom_color_specification": spec.name,
			}
		)
		item.insert(ignore_permissions=True)
		self.created_items.append(item.name)

		spec.reload()
		spec.color_name = f"Renamed {spec.color_name}"
		spec.color_family = "Blue"
		spec.save(ignore_permissions=True)  # must not raise

		item.reload()
		self.assertEqual(item.custom_color_code, spec.color_code)
		self.assertEqual(item.custom_color_family, "Blue")

	def test_unused_color_code_can_be_renamed(self):
		spec = self._make_spec(f"TSC-RN-{self.unique}")
		new_code = f"TSC-RN-NEW-{self.unique}"

		# autoname is field:color_code and frappe keeps the synced field
		# aligned with the document name on save, so renaming goes through
		# the rename_doc path (same one the on_update hook uses).
		frappe.rename_doc("Color Specification", spec.name, new_code, merge=False)
		self.created_specs[-1] = new_code  # the document was renamed in place
		self.assertTrue(frappe.db.exists("Color Specification", new_code))
		self.assertFalse(frappe.db.exists("Color Specification", f"TSC-RN-{self.unique}"))
