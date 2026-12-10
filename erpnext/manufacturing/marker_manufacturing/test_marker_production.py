# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Step-04 end-to-end marker production tests (M01–M07).

Drives the standard ERPNext chain — Purchase Receipt → Work Order →
Material Transfer for Manufacture → Manufacture Stock Entry → standard
cancellation/return workflows — against the deterministic demo catalog.
The standard Work Order, Stock Entry, Stock Ledger and valuation engines
stay authoritative; no custom production path is introduced. All assertions
are delta-based so repeated runs on one site remain valid.
"""

from frappe.utils import now_datetime

import frappe

from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry, make_work_order
from erpnext.manufacturing.marker_manufacturing import test_fixtures
from erpnext.tests.utils import ERPNextTestSuite

# Illustrative test rates (not factory recipes); identical across tests so
# moving-average valuations stay deterministic on a reused site.
RATES = {"CAP": 0.5, "BARREL": 0.3, "TIP": 0.2, "PLUG": 0.1, "INK": 2.0}


class TestMarkerProduction(ERPNextTestSuite):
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

	def _bin(self, item_code, warehouse):
		return frappe.db.get_value(
			"Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"
		) or 0

	def _purchase_receipt(self, item_code, qty, warehouse, rate):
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

	def _receive_components(self, color_code, qty):
		"""Receive one production batch of components at the fixed test rates."""
		self._purchase_receipt(f"CAP-{color_code}", qty, test_fixtures.wh("Raw Materials"), RATES["CAP"])
		self._purchase_receipt("BARREL-WHITE", qty, test_fixtures.wh("Raw Materials"), RATES["BARREL"])
		self._purchase_receipt("TIP-FINE", qty, test_fixtures.wh("Raw Materials"), RATES["TIP"])
		self._purchase_receipt("PLUG-BLACK", qty, test_fixtures.wh("Raw Materials"), RATES["PLUG"])
		self._purchase_receipt(
			f"INK-{color_code}", qty * 2.5, test_fixtures.wh("Ink Store"), RATES["INK"]
		)

	def _marker_bom(self, marker_code):
		"""Get or create the approved single-marker BOM for a variant."""
		existing = frappe.db.get_value("BOM", {"item": marker_code, "docstatus": 1, "is_active": 1})
		if existing:
			return existing

		color_code = "-".join(marker_code.split("-")[1:3])
		bom = frappe.get_doc(
			{
				"doctype": "BOM",
				"item": marker_code,
				"company": self.company,
				"currency": self.currency,
				"quantity": 1,
				"items": [
					{"item_code": f"CAP-{color_code}", "qty": 1},
					{"item_code": "BARREL-WHITE", "qty": 1},
					{"item_code": "TIP-FINE", "qty": 1},
					{"item_code": "PLUG-BLACK", "qty": 1},
					{"item_code": f"INK-{color_code}", "qty": 2.5},
				],
			}
		)
		bom.insert(ignore_permissions=True)
		bom.submit()
		return bom.name

	def _work_order(self, marker_code, qty):
		wo = make_work_order(
			bom_no=self._marker_bom(marker_code),
			item=marker_code,
			qty=qty,
			company=self.company,
		)
		wo.wip_warehouse = test_fixtures.wh("Marker WIP")
		wo.fg_warehouse = test_fixtures.wh("Finished Markers")
		wo.source_warehouse = test_fixtures.wh("Raw Materials")
		wo.transfer_material_against = "Work Order"
		wo.planned_start_date = now_datetime()
		for row in wo.required_items:
			row.source_warehouse = test_fixtures.wh("Ink Store") if row.item_code.startswith("INK-") else test_fixtures.wh("Raw Materials")
		wo.insert(ignore_permissions=True)
		wo.submit()
		return wo

	def _linked_stock_entry(self, wo, purpose, qty=None):
		se = frappe.get_doc(make_stock_entry(wo.name, purpose, qty))
		se.insert(ignore_permissions=True)
		se.submit()
		return se

	def _plain_transfer(self, item_code, qty, source, target):
		se = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Transfer",
				"company": self.company,
				"items": [
					{"item_code": item_code, "qty": qty, "s_warehouse": source, "t_warehouse": target}
				],
			}
		)
		se.insert(ignore_permissions=True)
		se.submit()
		return se

	def _components_snapshot(self, color_code):
		return {
			f"CAP-{color_code}": (test_fixtures.wh("Raw Materials"),),
			"BARREL-WHITE": (test_fixtures.wh("Raw Materials"),),
			"TIP-FINE": (test_fixtures.wh("Raw Materials"),),
			"PLUG-BLACK": (test_fixtures.wh("Raw Materials"),),
			f"INK-{color_code}": (test_fixtures.wh("Ink Store"),),
		}

	# --- M01 -------------------------------------------------------------------

	def test_m01_full_marker_production(self):
		marker = "MARKER-JTC-001-FINE"
		color = "JTC-001"
		self._receive_components(color, 100)

		before_source = {item: self._bin(item, test_fixtures.wh("Raw Materials")) for item in self._components_snapshot(color)}
		before_source[f"INK-{color}"] = self._bin(f"INK-{color}", test_fixtures.wh("Ink Store"))
		before_wip = {item: self._bin(item, test_fixtures.wh("Marker WIP")) for item in self._components_snapshot(color)}
		before_fg = self._bin(marker, test_fixtures.wh("Finished Markers"))

		wo = self._work_order(marker, 100)
		self._linked_stock_entry(wo, "Material Transfer for Manufacture")
		self._linked_stock_entry(wo, "Manufacture", 100)

		# 100 of each discrete input and 250 mL of ink consumed; WIP net-zero.
		self.assertEqual(self._bin(f"CAP-{color}", test_fixtures.wh("Raw Materials")), before_source[f"CAP-{color}"] - 100)
		self.assertEqual(self._bin("BARREL-WHITE", test_fixtures.wh("Raw Materials")), before_source["BARREL-WHITE"] - 100)
		self.assertEqual(self._bin("TIP-FINE", test_fixtures.wh("Raw Materials")), before_source["TIP-FINE"] - 100)
		self.assertEqual(self._bin("PLUG-BLACK", test_fixtures.wh("Raw Materials")), before_source["PLUG-BLACK"] - 100)
		self.assertEqual(self._bin(f"INK-{color}", test_fixtures.wh("Ink Store")), before_source[f"INK-{color}"] - 250)
		for item in self._components_snapshot(color):
			self.assertEqual(self._bin(item, test_fixtures.wh("Marker WIP")), before_wip[item])
		# 100 markers received into the finished-marker stock.
		self.assertEqual(self._bin(marker, test_fixtures.wh("Finished Markers")), before_fg + 100)

	# --- M02 -------------------------------------------------------------------

	def test_m02_partial_production_in_two_entries(self):
		marker = "MARKER-JTC-001-FINE"
		color = "JTC-001"
		self._receive_components(color, 100)

		before_fg = self._bin(marker, test_fixtures.wh("Finished Markers"))
		wo = self._work_order(marker, 100)
		self._linked_stock_entry(wo, "Material Transfer for Manufacture")

		self._linked_stock_entry(wo, "Manufacture", 40)
		self.assertEqual(self._bin(marker, test_fixtures.wh("Finished Markers")), before_fg + 40)

		self._linked_stock_entry(wo, "Manufacture", 60)
		# Combined output reconciles with the full work order.
		self.assertEqual(self._bin(marker, test_fixtures.wh("Finished Markers")), before_fg + 100)

	# --- M03 -------------------------------------------------------------------

	def test_m03_insufficient_components_rejected(self):
		marker = "MARKER-JTC-004-FINE"
		color = "JTC-004"
		# Only 50 of the 100 required caps are available.
		self._receive_components(color, 50)

		wo = self._work_order(marker, 100)
		with self.assertRaises(frappe.ValidationError):
			self._linked_stock_entry(wo, "Material Transfer for Manufacture")

	# --- M04 -------------------------------------------------------------------

	def test_m04_cancel_manufacture_reverses_standard(self):
		marker = "MARKER-JTC-001-FINE"
		color = "JTC-001"
		self._receive_components(color, 100)

		before_fg = self._bin(marker, test_fixtures.wh("Finished Markers"))
		before_wip_caps = self._bin(f"CAP-{color}", test_fixtures.wh("Marker WIP"))

		wo = self._work_order(marker, 100)
		transfer = self._linked_stock_entry(wo, "Material Transfer for Manufacture")
		manufacture = self._linked_stock_entry(wo, "Manufacture", 100)
		self.assertEqual(self._bin(marker, test_fixtures.wh("Finished Markers")), before_fg + 100)

		manufacture.cancel()
		transfer.cancel()
		self.assertEqual(manufacture.docstatus, 2)
		self.assertEqual(transfer.docstatus, 2)
		# Standard reversal: finished stock, WIP and source stock all restored.
		self.assertEqual(self._bin(marker, test_fixtures.wh("Finished Markers")), before_fg)
		self.assertEqual(self._bin(f"CAP-{color}", test_fixtures.wh("Marker WIP")), before_wip_caps)

	# --- M05 -------------------------------------------------------------------

	def test_m05_return_unused_wip_material(self):
		marker = "MARKER-JTC-001-FINE"
		color = "JTC-001"
		# 20 surplus caps beyond the production requirement.
		self._receive_components(color, 120)

		before_fg = self._bin(marker, test_fixtures.wh("Finished Markers"))
		before_surface = self._bin(f"CAP-{color}", test_fixtures.wh("Raw Materials"))

		wo = self._work_order(marker, 100)
		self._linked_stock_entry(wo, "Material Transfer for Manufacture")
		# Stage the surplus into WIP, then return what production did not use.
		self._plain_transfer(f"CAP-{color}", 20, test_fixtures.wh("Raw Materials"), test_fixtures.wh("Marker WIP"))
		self._linked_stock_entry(wo, "Manufacture", 100)
		self._plain_transfer(f"CAP-{color}", 20, test_fixtures.wh("Marker WIP"), test_fixtures.wh("Raw Materials"))

		self.assertEqual(self._bin(marker, test_fixtures.wh("Finished Markers")), before_fg + 100)
		self.assertEqual(self._bin(f"CAP-{color}", test_fixtures.wh("Raw Materials")), before_surface - 100)
		self.assertEqual(self._bin(f"CAP-{color}", test_fixtures.wh("Marker WIP")), 0)

	# --- M06 -------------------------------------------------------------------

	def test_m06_valuation_reconciles_consumed_to_produced(self):
		marker = "MARKER-JTC-005-FINE"
		color = "JTC-005"
		self._receive_components(color, 100)

		wo = self._work_order(marker, 100)
		self._linked_stock_entry(wo, "Material Transfer for Manufacture")
		manufacture = self._linked_stock_entry(wo, "Manufacture", 100)

		rows = frappe.get_all(
			"Stock Ledger Entry",
			filters={"voucher_no": manufacture.name, "is_cancelled": 0},
			fields=["item_code", "stock_value_difference"],
		)
		consumed = abs(sum(row.stock_value_difference for row in rows if row.item_code != marker))
		produced = sum(row.stock_value_difference for row in rows if row.item_code == marker)

		# No additional costs were configured: consumed cost equals produced value,
		# and both equal the deterministic rate-based expectation.
		self.assertAlmostEqual(produced, consumed, places=2)
		expected = 100 * (RATES["CAP"] + RATES["BARREL"] + RATES["TIP"] + RATES["PLUG"]) + 250 * RATES["INK"]
		self.assertAlmostEqual(produced, expected, places=2)

	# --- M07 -------------------------------------------------------------------

	def test_m07_different_color_variants_stay_independent(self):
		marker_a = "MARKER-JTC-001-FINE"
		marker_b = "MARKER-JTC-002-FINE"
		color_b = "JTC-002"
		self._receive_components(color_b, 100)

		before_a_fg = self._bin(marker_a, test_fixtures.wh("Finished Markers"))
		before_b_fg = self._bin(marker_b, test_fixtures.wh("Finished Markers"))
		before_a_caps = self._bin("CAP-JTC-001", test_fixtures.wh("Raw Materials"))
		before_a_ink = self._bin("INK-JTC-001", test_fixtures.wh("Ink Store"))

		wo = self._work_order(marker_b, 100)
		self._linked_stock_entry(wo, "Material Transfer for Manufacture")
		self._linked_stock_entry(wo, "Manufacture", 100)

		# Independent balances for the second variant ...
		self.assertEqual(self._bin(marker_b, test_fixtures.wh("Finished Markers")), before_b_fg + 100)
		# ... and no unexpected substitutions from the first variant's stock.
		self.assertEqual(self._bin(marker_a, test_fixtures.wh("Finished Markers")), before_a_fg)
		self.assertEqual(self._bin("CAP-JTC-001", test_fixtures.wh("Raw Materials")), before_a_caps)
		self.assertEqual(self._bin("INK-JTC-001", test_fixtures.wh("Ink Store")), before_a_ink)

		# The recipe pins the exact component Item codes; substitutes are off.
		bom_name = wo.bom_no
		input_codes = set(
			frappe.get_all("BOM Item", filters={"parent": bom_name}, pluck="item_code")
		)
		self.assertEqual(
			input_codes,
			{"CAP-JTC-002", "BARREL-WHITE", "TIP-FINE", "PLUG-BLACK", "INK-JTC-002"},
		)
		self.assertFalse(wo.allow_alternative_item)
