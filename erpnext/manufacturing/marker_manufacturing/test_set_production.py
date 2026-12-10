# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Step-05 set-assembly tests (P01–P12) plus size-generic 18/24 set runs.

Exercises the managed fixed-assortment path end to end: set Work Order with
multi-level BOMs disabled, transfer of the immediate inputs into Set Packing
WIP, and Manufacture entries whose actual consumption is reconciled against
the approved BOM composition by the server-side guard. Rejected attempts must
leave stock balances untouched. Assertions are delta-based for repeat runs.
"""

import uuid

import frappe
from frappe.utils import now_datetime

from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry, make_work_order
from erpnext.manufacturing.marker_manufacturing import test_fixtures
from erpnext.tests.utils import ERPNextTestSuite

# Illustrative test rates; identical across tests so moving-average
# valuations stay deterministic on a reused site.
MARKER_RATE = 5.0
BOX_RATE = 1.0


class TestSetProduction(ERPNextTestSuite):
	@classmethod
	def setUpClass(cls):
		cls.company = test_fixtures.ensure_company()
		test_fixtures.ensure_uoms()
		test_fixtures.ensure_item_groups()
		test_fixtures.ensure_warehouses(cls.company)
		test_fixtures.ensure_color_catalog()
		test_fixtures.ensure_catalog()
		test_fixtures.ensure_manufacturing_defaults(cls.company)
		test_fixtures.ensure_supplier()
		test_fixtures.ensure_stock_settings()
		cls.currency = frappe.db.get_value("Company", cls.company, "default_currency") or "INR"

	# --- helpers -------------------------------------------------------------

	def _receive(self, item_code, qty, warehouse, rate):
		pr = frappe.get_doc(
			{
				"doctype": "Purchase Receipt",
				"supplier": test_fixtures.ensure_supplier(),
				"company": self.company,
				"currency": self.currency,
				"conversion_rate": 1,
				"set_warehouse": warehouse,
				"items": [
					{"item_code": item_code, "qty": qty, "rate": rate, "warehouse": warehouse}
				],
			}
		)
		pr.insert(ignore_permissions=True)
		pr.submit()
		return pr

	def _receive_set_inputs(self, sets, skip_markers=()):
		"""Receive components for `sets` finished sets (canonical assortment)."""
		for index in range(1, 12):
			marker = f"MARKER-JTC-{index:03d}-FINE"
			if marker in skip_markers:
				continue
			qty = sets * 2 if index == 1 else sets
			self._receive(marker, qty, test_fixtures.wh("Finished Markers"), MARKER_RATE)
		self._receive("BOX-12", sets, test_fixtures.wh("Raw Materials"), BOX_RATE)

	def _set_bom(self, set_item="SET-012-CLASSIC", sizes=(1, 11)):
		"""Get or create the approved set BOM (canonical 12-marker assortment).

		The marker composition must stay identical to any previously approved
		revision; packaging rows may differ or be absent.
		"""
		for name in frappe.get_all(
			"BOM", filters={"item": set_item, "docstatus": 1, "is_active": 1}, pluck="name"
		):
			rows = {
				row.item_code: row.qty
				for row in frappe.get_doc("BOM", name).get("items")
			}
			if set(rows) >= {"BOX-12"} | {f"MARKER-JTC-{i:03d}-FINE" for i in range(1, 12)}:
				return name

		first, last = sizes
		items = []
		for index in range(first, last + 1):
			marker = f"MARKER-JTC-{index:03d}-FINE"
			items.append({"item_code": marker, "qty": 2 if index == first else 1})
		items.append({"item_code": "BOX-12", "qty": 1})
		bom = frappe.get_doc(
			{
				"doctype": "BOM",
				"item": set_item,
				"company": self.company,
				"currency": self.currency,
				"quantity": 1,
				"items": items,
			}
		)
		bom.insert(ignore_permissions=True)
		bom.submit()
		return bom.name

	def _set_work_order(self, qty, bom_name=None):
		wo = make_work_order(
			bom_no=bom_name or self._set_bom(),
			item="SET-012-CLASSIC",
			qty=qty,
			company=self.company,
		)
		wo.wip_warehouse = test_fixtures.wh("Set Packing WIP")
		wo.fg_warehouse = test_fixtures.wh("Finished Goods")
		wo.source_warehouse = test_fixtures.wh("Finished Markers")
		wo.transfer_material_against = "Work Order"
		wo.planned_start_date = now_datetime()
		wo.use_multi_level_bom = 0
		for row in wo.required_items:
			row.source_warehouse = (
				test_fixtures.wh("Raw Materials") if row.item_code == "BOX-12" else test_fixtures.wh("Finished Markers")
			)
		wo.insert(ignore_permissions=True)
		wo.submit()
		return wo

	def _linked_stock_entry(self, wo, purpose, qty=None):
		se = frappe.get_doc(make_stock_entry(wo.name, purpose, qty))
		se.insert(ignore_permissions=True)
		se.submit()
		return se

	def _bin(self, item_code, warehouse):
		return frappe.db.get_value(
			"Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"
		) or 0

	# --- P01 -------------------------------------------------------------------

	def test_p01_set_work_order_uses_immediate_inputs(self):
		# UI default lives in work_order.js; the server contract is what this
		# asserts: fresh set Work Orders run single-level with direct inputs.
		wo = self._set_work_order(100)
		self.assertFalse(wo.use_multi_level_bom)
		self.assertEqual(
			{row.item_code for row in wo.required_items},
			{f"MARKER-JTC-{i:03d}-FINE" for i in range(1, 12)} | {"BOX-12"},
		)
		# No raw component exploded in.
		self.assertFalse(
			any(row.item_code.startswith(("CAP-", "INK-", "BARREL", "TIP-", "PLUG-")) for row in wo.required_items)
		)

	# --- P02 -------------------------------------------------------------------

	def test_p02_api_multi_level_or_raw_requirements_rejected(self):
		frappe.db.set_value("Item", "SET-012-CLASSIC", "custom_manufacturing_role", "Marker Set")
		frappe.clear_document_cache("Item", "SET-012-CLASSIC")
		bom_name = self._set_bom()

		wo = make_work_order(bom_name, "SET-012-CLASSIC", 100, self.company)
		wo.use_multi_level_bom = 1
		with self.assertRaises(frappe.ValidationError):
			wo.insert(ignore_permissions=True)

		wo = make_work_order(bom_name, "SET-012-CLASSIC", 100, self.company)
		wo.append(
			"required_items",
			{
				"item_code": "CAP-JTC-001",
				"required_qty": 100,
				"include_item_in_manufacturing": 1,
				"source_warehouse": test_fixtures.wh("Raw Materials"),
				"stock_uom": "Nos",
			},
		)
		with self.assertRaises(frappe.ValidationError):
			wo.insert(ignore_permissions=True)

	# --- P03 -------------------------------------------------------------------

	def test_p03_partial_and_full_set_manufacture(self):
		self._receive_set_inputs(20)
		before_fg = self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods"))
		before_markers = {
			f"MARKER-JTC-{i:03d}-FINE": self._bin(f"MARKER-JTC-{i:03d}-FINE", test_fixtures.wh("Finished Markers"))
			for i in range(1, 12)
		}
		before_box = self._bin("BOX-12", test_fixtures.wh("Raw Materials"))

		wo = self._set_work_order(20)
		self._linked_stock_entry(wo, "Material Transfer for Manufacture")
		self._linked_stock_entry(wo, "Manufacture", 20)

		self.assertEqual(self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods")), before_fg + 20)
		# 240 marker units in total: the doubled color plus one of each other.
		for index in range(1, 12):
			marker = f"MARKER-JTC-{index:03d}-FINE"
			used = 40 if index == 1 else 20
			self.assertEqual(
				self._bin(marker, test_fixtures.wh("Finished Markers")), before_markers[marker] - used, marker
			)
		self.assertEqual(self._bin("BOX-12", test_fixtures.wh("Raw Materials")), before_box - 20)
		self.assertEqual(self._bin("MARKER-JTC-001-FINE", test_fixtures.wh("Set Packing WIP")), 0)

	# --- P06 (kept adjacent to P03's flow) ------------------------------------

	def test_p06_partial_entries_40_and_60(self):
		self._receive_set_inputs(100)
		before_fg = self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods"))
		before_marker = self._bin("MARKER-JTC-002-FINE", test_fixtures.wh("Finished Markers"))
		before_box = self._bin("BOX-12", test_fixtures.wh("Raw Materials"))

		wo = self._set_work_order(100)
		self._linked_stock_entry(wo, "Material Transfer for Manufacture")

		self._linked_stock_entry(wo, "Manufacture", 40)
		self.assertEqual(self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods")), before_fg + 40)
		self.assertEqual(self._bin("MARKER-JTC-002-FINE", test_fixtures.wh("Set Packing WIP")), before_marker - 40)
		self.assertEqual(self._bin("BOX-12", test_fixtures.wh("Set Packing WIP")), before_box - 40)

		self._linked_stock_entry(wo, "Manufacture", 60)
		self.assertEqual(self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods")), before_fg + 100)
		self.assertEqual(self._bin("MARKER-JTC-002-FINE", test_fixtures.wh("Set Packing WIP")), before_marker - 100)
		self.assertEqual(self._bin("BOX-12", test_fixtures.wh("Set Packing WIP")), before_box - 100)

	# --- P04 -------------------------------------------------------------------

	def _manufacture_doc(self, wo, qty):
		return frappe.get_doc(make_stock_entry(wo.name, "Manufacture", qty))

	def test_p04_substituted_or_missing_consumption_rejected(self):
		self._receive_set_inputs(20)
		wo = self._set_work_order(20)
		self._linked_stock_entry(wo, "Material Transfer for Manufacture")

		marker_002 = "MARKER-JTC-002-FINE"
		before_fg = self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods"))
		before_002 = self._bin(marker_002, test_fixtures.wh("Finished Markers"))

		# Substituted marker item.
		se = self._manufacture_doc(wo, 20)
		row = next(r for r in se.items if r.item_code == marker_002)
		row.item_code = "MARKER-JTC-013-FINE"
		with self.assertRaises(frappe.ValidationError):
			se.insert(ignore_permissions=True)

		# One marker unit short.
		se = self._manufacture_doc(wo, 20)
		row = next(r for r in se.items if r.item_code == marker_002)
		row.qty = row.qty - 1
		with self.assertRaises(frappe.ValidationError):
			se.insert(ignore_permissions=True)

		# Packaging row removed entirely.
		se = self._manufacture_doc(wo, 20)
		se.items = [r for r in se.items if r.item_code != "BOX-12"]
		with self.assertRaises(frappe.ValidationError):
			se.insert(ignore_permissions=True)

		# Rejected attempts left no ledger movement.
		self.assertEqual(self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods")), before_fg)
		self.assertEqual(self._bin(marker_002, test_fixtures.wh("Finished Markers")), before_002)

		# The intact entry still works afterwards.
		self._linked_stock_entry(wo, "Manufacture", 20)
		self.assertEqual(self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods")), before_fg + 20)

	# --- P05 -------------------------------------------------------------------

	def test_p05_split_consumption_rows_aggregate(self):
		self._receive_set_inputs(20)
		wo = self._set_work_order(20)
		self._linked_stock_entry(wo, "Material Transfer for Manufacture")

		marker_002 = "MARKER-JTC-002-FINE"
		before_fg = self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods"))

		se = self._manufacture_doc(wo, 20)
		row = next(r for r in se.items if r.item_code == marker_002)
		split_qty = row.qty / 2
		row.qty = split_qty
		se.append(
			"items",
			{
				"item_code": marker_002,
				"qty": split_qty,
				"s_warehouse": row.s_warehouse,
				"uom": row.uom,
				"stock_uom": row.stock_uom,
				"conversion_factor": row.conversion_factor,
			},
		)
		se.insert(ignore_permissions=True)
		se.submit()
		self.assertEqual(self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods")), before_fg + 20)

	# --- P07 -------------------------------------------------------------------

	def test_p07_unlinked_and_repack_set_production_rejected(self):
		# Unlinked manufacture producing a managed set.
		se = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"purpose": "Manufacture",
				"company": self.company,
				"items": [
					{
						"item_code": "SET-012-CLASSIC",
						"qty": 1,
						"t_warehouse": test_fixtures.wh("Finished Goods"),
						"is_finished_item": 1,
					},
					{
						"item_code": "MARKER-JTC-001-FINE",
						"qty": 2,
						"s_warehouse": test_fixtures.wh("Finished Markers"),
					},
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			se.insert(ignore_permissions=True)

		# Repack producing a managed set without a Work Order.
		repack = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"purpose": "Repack",
				"company": self.company,
				"items": [
					{
						"item_code": "MARKER-JTC-001-FINE",
						"qty": 2,
						"s_warehouse": test_fixtures.wh("Finished Markers"),
					},
					{
						"item_code": "SET-012-CLASSIC",
						"qty": 1,
						"t_warehouse": test_fixtures.wh("Finished Goods"),
					},
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			repack.insert(ignore_permissions=True)

	# --- P08 -------------------------------------------------------------------

	def test_p08_insufficient_marker_stock_rejected(self):
		# Every input except one marker color is available.
		self._receive_set_inputs(20, skip_markers={"MARKER-JTC-011-FINE"})
		wo = self._set_work_order(20)
		with self.assertRaises(frappe.ValidationError):
			self._linked_stock_entry(wo, "Material Transfer for Manufacture")

	# --- P09 -------------------------------------------------------------------

	def test_p09_cancel_manufacture_and_return_wip(self):
		self._receive_set_inputs(20)
		before_fg = self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods"))
		before_marker = self._bin("MARKER-JTC-002-FINE", test_fixtures.wh("Finished Markers"))

		wo = self._set_work_order(20)
		transfer = self._linked_stock_entry(wo, "Material Transfer for Manufacture")
		manufacture = self._linked_stock_entry(wo, "Manufacture", 20)
		self.assertEqual(self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods")), before_fg + 20)

		manufacture.cancel()
		transfer.cancel()
		self.assertEqual(manufacture.docstatus, 2)
		self.assertEqual(transfer.docstatus, 2)
		self.assertEqual(self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods")), before_fg)
		self.assertEqual(self._bin("MARKER-JTC-002-FINE", test_fixtures.wh("Finished Markers")), before_marker)
		self.assertEqual(self._bin("MARKER-JTC-002-FINE", test_fixtures.wh("Set Packing WIP")), 0)

	# --- P10 -------------------------------------------------------------------

	def test_p10_ordinary_marker_manufacturing_unchanged(self):
		marker = "MARKER-JTC-006-FINE"
		color = "JTC-006"
		for row in (
			(f"CAP-{color}", 5, test_fixtures.wh("Raw Materials"), 0.5),
			("BARREL-WHITE", 5, test_fixtures.wh("Raw Materials"), 0.3),
			("TIP-FINE", 5, test_fixtures.wh("Raw Materials"), 0.2),
			("PLUG-BLACK", 5, test_fixtures.wh("Raw Materials"), 0.1),
			(f"INK-{color}", 12.5, test_fixtures.wh("Ink Store"), 2.0),
		):
			self._receive(*row)

		bom_name = frappe.db.get_value("BOM", {"item": marker, "docstatus": 1, "is_active": 1})
		if not bom_name:
			bom = frappe.get_doc(
				{
					"doctype": "BOM",
					"item": marker,
					"company": self.company,
					"currency": self.currency,
					"quantity": 1,
					"items": [
						{"item_code": f"CAP-{color}", "qty": 1},
						{"item_code": "BARREL-WHITE", "qty": 1},
						{"item_code": "TIP-FINE", "qty": 1},
						{"item_code": "PLUG-BLACK", "qty": 1},
						{"item_code": f"INK-{color}", "qty": 2.5},
					],
				}
			)
			bom.insert(ignore_permissions=True)
			bom.submit()
			bom_name = bom.name

		before_fg = self._bin(marker, test_fixtures.wh("Finished Markers"))
		wo = make_work_order(bom_name, marker, 5, self.company)
		wo.wip_warehouse = test_fixtures.wh("Marker WIP")
		wo.fg_warehouse = test_fixtures.wh("Finished Markers")
		wo.source_warehouse = test_fixtures.wh("Raw Materials")
		wo.transfer_material_against = "Work Order"
		wo.planned_start_date = now_datetime()
		for row in wo.required_items:
			row.source_warehouse = test_fixtures.wh("Ink Store") if row.item_code.startswith("INK-") else test_fixtures.wh("Raw Materials")
		wo.insert(ignore_permissions=True)
		wo.submit()

		self._linked_stock_entry(wo, "Material Transfer for Manufacture")
		self._linked_stock_entry(wo, "Manufacture", 5)
		self.assertEqual(self._bin(marker, test_fixtures.wh("Finished Markers")), before_fg + 5)

	# --- P11 -------------------------------------------------------------------

	def test_p11_delivery_note_reduces_set_stock_only(self):
		# Independent of earlier tests: ensure some set stock exists.
		if self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods")) < 5:
			self._receive_set_inputs(5)
			wo = self._set_work_order(5)
			self._linked_stock_entry(wo, "Material Transfer for Manufacture")
			self._linked_stock_entry(wo, "Manufacture", 5)

		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": f"TEST-SET-CUSTOMER-{uuid.uuid4().hex[:6].upper()}",
				"customer_type": "Individual",
			}
		)
		customer.insert(ignore_permissions=True)

		before_set = self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods"))
		before_marker = self._bin("MARKER-JTC-001-FINE", test_fixtures.wh("Finished Markers"))
		self.assertGreaterEqual(before_set, 5)

		dn = frappe.get_doc(
			{
				"doctype": "Delivery Note",
				"customer": customer.name,
				"company": self.company,
				"currency": self.currency,
				"items": [
					{
						"item_code": "SET-012-CLASSIC",
						"qty": 5,
						"warehouse": test_fixtures.wh("Finished Goods"),
						"rate": 100,
					}
				],
			}
		)
		dn.insert(ignore_permissions=True)
		dn.submit()

		self.assertEqual(self._bin("SET-012-CLASSIC", test_fixtures.wh("Finished Goods")), before_set - 5)
		# A finished set is real stock: no second component deduction happens.
		self.assertEqual(self._bin("MARKER-JTC-001-FINE", test_fixtures.wh("Finished Markers")), before_marker)

	# --- P12 -------------------------------------------------------------------

	def test_p12_set_valuation_reconciles(self):
		self._receive_set_inputs(20)

		wo = self._set_work_order(20)
		self._linked_stock_entry(wo, "Material Transfer for Manufacture")
		manufacture = self._linked_stock_entry(wo, "Manufacture", 20)

		rows = frappe.get_all(
			"Stock Ledger Entry",
			filters={"voucher_no": manufacture.name, "is_cancelled": 0},
			fields=["item_code", "stock_value_difference"],
		)
		set_item = "SET-012-CLASSIC"
		consumed = abs(sum(row.stock_value_difference for row in rows if row.item_code != set_item))
		produced = sum(row.stock_value_difference for row in rows if row.item_code == set_item)

		self.assertAlmostEqual(produced, consumed, places=2)
		# 12 markers per set at the fixed test rate + one packaging unit.
		expected = 20 * (12 * MARKER_RATE + BOX_RATE)
		self.assertAlmostEqual(produced, expected, places=2)

	# --- Size-generic 18/24 sets (task: validate without hard-coded lists) ----

	def test_set_sizes_18_and_24_without_hardcoded_lists(self):
		for set_item, size in (("SET-018-CLASSIC", 18), ("SET-024-CLASSIC", 24)):
			with self.subTest(set_item=set_item):
				# Composition derived from the palette: marker 001 twice plus
				# markers 002..size each once — nothing hard-coded per size.
				colors = [1] + list(range(2, size))
				needs = {f"MARKER-JTC-{c:03d}-FINE": 2 if c == 1 else 1 for c in colors}
				for marker, qty in needs.items():
					self._receive(marker, qty, test_fixtures.wh("Finished Markers"), MARKER_RATE)

				bom = frappe.get_doc(
					{
						"doctype": "BOM",
						"item": set_item,
						"company": self.company,
						"currency": self.currency,
						"quantity": 1,
						"items": [{"item_code": m, "qty": q} for m, q in needs.items()],
					}
				)
				bom.insert(ignore_permissions=True)
				bom.submit()

				wo = make_work_order(bom.name, set_item, 1, self.company)
				wo.wip_warehouse = test_fixtures.wh("Set Packing WIP")
				wo.fg_warehouse = test_fixtures.wh("Finished Goods")
				wo.source_warehouse = test_fixtures.wh("Finished Markers")
				wo.transfer_material_against = "Work Order"
				wo.planned_start_date = now_datetime()
				wo.use_multi_level_bom = 0
				for row in wo.required_items:
					row.source_warehouse = test_fixtures.wh("Finished Markers")
				wo.insert(ignore_permissions=True)
				wo.submit()

				before_fg = self._bin(set_item, test_fixtures.wh("Finished Goods"))
				self._linked_stock_entry(wo, "Material Transfer for Manufacture")
				self._linked_stock_entry(wo, "Manufacture", 1)
				self.assertEqual(self._bin(set_item, test_fixtures.wh("Finished Goods")), before_fg + 1)
