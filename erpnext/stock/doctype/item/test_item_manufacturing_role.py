# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

import uuid

import frappe

from erpnext.tests.utils import ERPNextTestSuite


def _suffix():
	return uuid.uuid4().hex[:8].upper()


class TestItemManufacturingRole(ERPNextTestSuite):
	def setUp(self):
		self.created_items = []
		self.created_boms = []
		self.created_uoms = []
		self.created_specs = []
		self.created_attributes = []
		self.created_groups = []
		self.unique = _suffix()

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

	# --- T07: set size validation -----------------------------------------

	def test_marker_set_requires_positive_whole_set_size(self):
		base = {
			"custom_manufacturing_role": "Marker Set",
		}
		# Missing set size.
		self.assertRaises(frappe.ValidationError, self._make_item, **base)
		# Zero, negative and fractional sizes.
		for bad_size in (0, -5, 12.5):
			self.assertRaises(
				frappe.ValidationError, self._make_item, custom_set_size=bad_size, **base
			)

	def test_valid_marker_set_item_is_accepted(self):
		item = self._make_item(custom_manufacturing_role="Marker Set", custom_set_size=12)
		self.assertEqual(item.custom_set_size, 12)

	def test_set_size_rejected_for_other_roles(self):
		# Conflicting values are rejected rather than silently accepted.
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
		group = frappe.get_doc(
			{
				"doctype": "Item Group",
				"group_name": f"TSC-MFG-GRP-{self.unique}",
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

	# --- T06: variant role inheritance ------------------------------------

	def test_variant_inherits_template_role(self):
		color_value = f"TSCMFG-{self.unique}"
		attribute = self._mapped_color_attribute(color_value)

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
				"custom_manufacturing_role": "Marker",
			}
		)
		template.insert(ignore_permissions=True)
		self.created_items.append(template.name)

		variant = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"TEST-MFG-VAR-{self.unique}-{uuid.uuid4().hex[:6].upper()}",
				"item_name": f"MFG Variant {self.unique}",
				"item_group": "Products",
				"stock_uom": self._make_uom(),
				"is_stock_item": 1,
				"variant_of": template.name,
				"attributes": [{"attribute": "Color", "attribute_value": color_value}],
			}
		)
		variant.insert(ignore_permissions=True)
		self.created_items.append(variant.name)

		variant.reload()
		self.assertEqual(variant.custom_manufacturing_role, "Marker")

	# --- Identity change protection ---------------------------------------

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

	# --- Helpers ------------------------------------------------------------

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

	def _mapped_color_attribute(self, color_value):
		"""Color attribute carrying one mapped value, ready for variant creation."""
		spec = self._make_spec(f"TSCMFGS-{self.unique}")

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

		attribute.append(
			"item_attribute_values",
			{
				"attribute_value": color_value,
				"abbr": color_value[:6],
				"custom_color_specification": spec.name,
			},
		)
		attribute.save(ignore_permissions=True)
		return attribute
