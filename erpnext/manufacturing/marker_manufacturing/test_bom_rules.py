# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Step-03 BOM acceptance tests (B01–B10).

Tests real document submission (not only the pure helpers): managed marker
and set BOMs are rejected/accepted exactly as the plan requires, while
unclassified BOMs keep standard ERPNext behaviour. Set-composition history
is exercised through retained (including cancelled) revisions.
"""

import uuid

import frappe
from frappe.utils import flt

from erpnext.manufacturing.marker_manufacturing import test_fixtures
from erpnext.stock.doctype.stock_entry.stock_entry_utils import make_stock_entry
from erpnext.tests.utils import ERPNextTestSuite


class TestBomRules(ERPNextTestSuite):
	@classmethod
	def setUpClass(cls):
		cls.company = test_fixtures.ensure_company()
		test_fixtures.ensure_uoms()
		test_fixtures.ensure_item_groups()
		test_fixtures.ensure_warehouses(cls.company)
		test_fixtures.ensure_color_catalog()
		test_fixtures.ensure_catalog()
		cls.currency = frappe.db.get_value("Company", cls.company, "default_currency") or "INR"

	def setUp(self):
		self.created_items = []
		self.created_boms = []

	def tearDown(self):
		for bom_name in self.created_boms:
			try:
				bom = frappe.get_doc("BOM", bom_name)
				if bom.docstatus == 1:
					bom.cancel()
				frappe.delete_doc("BOM", bom_name, force=True, ignore_permissions=True)
			except Exception:
				pass

		for item_code in self.created_items:
			try:
				frappe.delete_doc("Item", item_code, force=True, ignore_permissions=True)
			except Exception:
				pass

	# --- helpers ------------------------------------------------------------

	def _markers(self, first=1, last=12):
		return [f"MARKER-JTC-{i:03d}-FINE" for i in range(first, last + 1)]

	def _row(self, item_code, qty=1, **kwargs):
		row = {"item_code": item_code, "qty": qty}
		row.update(kwargs)
		return row

	def _bom(self, output_item, rows, quantity=1):
		return frappe.get_doc(
			{
				"doctype": "BOM",
				"item": output_item,
				"company": self.company,
				"currency": self.currency,
				"quantity": quantity,
				"items": rows,
			}
		)

	def _submit(self, doc):
		doc.insert(ignore_permissions=True)
		self.created_boms.append(doc.name)
		doc.submit()
		return doc

	def _make_set_item(self, size=12):
		code = f"TEST-SET-{size}-{uuid.uuid4().hex[:6].upper()}"
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": "Marker Sets",
				"stock_uom": "Nos",
				"is_stock_item": 1,
				"custom_manufacturing_role": "Marker Set",
				"custom_set_size": size,
			}
		)
		item.insert(ignore_permissions=True)
		self.created_items.append(code)
		return code

	def _make_unclassified_item(self):
		code = f"TEST-PLAIN-{uuid.uuid4().hex[:6].upper()}"
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": "Products",
				"stock_uom": "Nos",
				"is_stock_item": 1,
			}
		)
		item.insert(ignore_permissions=True)
		self.created_items.append(code)
		return code

	def _make_alternative_marker(self):
		code = f"TEST-ALTMARK-{uuid.uuid4().hex[:6].upper()}"
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": "Fine Tip Markers",
				"stock_uom": "Nos",
				"is_stock_item": 1,
				"allow_alternative_item": 1,
				"custom_manufacturing_role": "Marker",
				"custom_color_specification": frappe.db.get_value(
					"Color Specification", {"active": 1}, "name"
				),
			}
		)
		item.insert(ignore_permissions=True)
		self.created_items.append(code)
		return code

	def _make_boxed_marker(self):
		"""Marker item whose stock UOM (Nos) converts 1:12 from Box."""
		code = f"TEST-BOXMARK-{uuid.uuid4().hex[:6].upper()}"
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": "Fine Tip Markers",
				"stock_uom": "Nos",
				"is_stock_item": 1,
				"custom_manufacturing_role": "Marker",
				"custom_color_specification": frappe.db.get_value(
					"Color Specification", {"active": 1}, "name"
				),
				"uoms": [{"uom": "Box", "conversion_factor": 12}],
			}
		)
		item.insert(ignore_permissions=True)
		self.created_items.append(code)
		return code

	# --- B01/B02: marker BOM input roles ------------------------------------

	def test_b01_marker_bom_with_component_inputs_accepted(self):
		# A red marker may consume a white barrel: colors are never inferred.
		doc = self._submit(
			self._bom(
				"MARKER-JTC-001-FINE",
				[
					self._row("CAP-JTC-001"),
					self._row("BARREL-WHITE"),
					self._row("TIP-FINE"),
					self._row("PLUG-BLACK"),
					self._row("INK-JTC-001", 2.5),
				],
			)
		)
		self.assertEqual(doc.docstatus, 1)

	def test_b02_marker_bom_rejects_set_or_unclassified_inputs(self):
		with self.assertRaises(frappe.ValidationError):
			self._submit(
				self._bom(
					"MARKER-JTC-002-FINE",
					[self._row("CAP-JTC-002"), self._row("SET-012-CLASSIC")],
				)
			)

		plain = self._make_unclassified_item()
		with self.assertRaises(frappe.ValidationError):
			self._submit(
				self._bom(
					"MARKER-JTC-003-FINE",
					[self._row("CAP-JTC-003"), self._row(plain)],
				)
			)

	# --- B03/B04: fixed assortment counts -----------------------------------

	def test_b03_set_bom_with_wrong_marker_count_rejected(self):
		set_item = self._make_set_item()
		with self.assertRaises(frappe.ValidationError):
			self._submit(self._bom(set_item, [self._row(m) for m in self._markers(1, 11)]))
		with self.assertRaises(frappe.ValidationError):
			self._submit(self._bom(set_item, [self._row(m) for m in self._markers(1, 13)]))

	def test_b04_set_bom_with_intentional_repeats_accepted(self):
		# 12 units with a repeated color; duplicates aggregate into the multiset.
		rows = [self._row("MARKER-JTC-001-FINE", 2)] + [
			self._row(m) for m in self._markers(2, 11)
		]
		doc = self._submit(self._bom("SET-012-CLASSIC", rows))
		self.assertEqual(doc.docstatus, 1)

	# --- B05: alternate UOM normalization -----------------------------------

	def test_b05_alternate_uom_normalizes_to_stock_units(self):
		boxed_marker = self._make_boxed_marker()
		set_item = self._make_set_item()
		doc = self._submit(
			self._bom(set_item, [self._row(boxed_marker, 1, uom="Box", conversion_factor=12)])
		)
		# One box of twelve counts as twelve stock units.
		self.assertEqual(flt(doc.items[0].stock_qty), 12)
		self.assertEqual(doc.docstatus, 1)

	# --- B06: fractional quantities / output size ---------------------------

	def test_b06_fractional_markers_or_output_quantity_rejected(self):
		set_item = self._make_set_item()
		with self.assertRaises(frappe.ValidationError):
			self._submit(self._bom(set_item, [self._row("MARKER-JTC-001-FINE", 12.5)]))
		with self.assertRaises(frappe.ValidationError):
			self._submit(
				self._bom(set_item, [self._row(m) for m in self._markers()], quantity=2)
			)

	# --- B07: set input restrictions -----------------------------------------

	def test_b07_set_bom_rejects_component_nested_set_or_alternative(self):
		set_item = self._make_set_item()
		base = [self._row(m) for m in self._markers()]

		# A raw component (cap) inside a set BOM.
		with self.assertRaises(frappe.ValidationError):
			self._submit(self._bom(set_item, base + [self._row("CAP-JTC-001")]))

		# Another (nested) set inside a set BOM.
		with self.assertRaises(frappe.ValidationError):
			self._submit(self._bom(set_item, base + [self._row("SET-018-CLASSIC")]))

		# An alternative/substitutable item among set inputs.
		alternative = self._make_alternative_marker()
		with self.assertRaises(frappe.ValidationError):
			self._submit(self._bom(set_item, base[:11] + [self._row(alternative)]))

	# --- B08/B09: revision identity rules -----------------------------------

	def test_b08_packaging_only_revision_accepted(self):
		set_item = self._make_set_item()
		base = [self._row(m) for m in self._markers()]
		self._submit(self._bom(set_item, base + [self._row("BOX-12")]))
		# The marker composition is unchanged; packaging may differ.
		self._submit(self._bom(set_item, base + [self._row("BOX-18")]))

	def test_b09_revision_cannot_substitute_markers_once_in_production(self):
		set_item = self._make_set_item()
		v1 = self._submit(self._bom(set_item, [self._row(m) for m in self._markers(1, 12)]))

		# Put the SKU into production so the composition becomes immutable.
		make_stock_entry(
			item_code=set_item,
			qty=1,
			company=self.company,
			to_warehouse=test_fixtures.wh("Finished Goods"),
			rate=1,
		)

		v1.cancel()
		self.assertEqual(v1.docstatus, 2)

		# Same composition after cancelling the first revision: still allowed.
		self._submit(self._bom(set_item, [self._row(m) for m in self._markers(1, 12)]))

		# Substituting one marker for another: rejected against the retained
		# (now cancelled) first approval.
		with self.assertRaises(frappe.ValidationError):
			self._submit(
				self._bom(set_item, [self._row(m) for m in self._markers(2, 13)])
			)

	def test_b09b_pre_use_composition_correction_allowed_for_admin(self):
		set_item = self._make_set_item()
		self._submit(self._bom(set_item, [self._row(m) for m in self._markers(1, 12)]))
		# Deliberate administrative correction while the SKU is unused: the
		# first approved composition may still be fixed before production.
		self._submit(self._bom(set_item, [self._row(m) for m in self._markers(2, 13)]))

	# --- B10: standard behaviour unchanged ----------------------------------

	def test_b10_standard_bom_for_unclassified_item_is_unchanged(self):
		plain = self._make_unclassified_item()
		doc = self._submit(self._bom(plain, [self._row("BARREL-WHITE")]))
		self.assertEqual(doc.docstatus, 1)
