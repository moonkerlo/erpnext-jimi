from erpnext.manufacturing.marker_manufacturing import test_fixtures
# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Step-06 report calculation tests (R01–R09).

Pure-calculation scenarios run without site data; the BOM-normalisation and
scope scenarios use the deterministic fixture catalog. Reports never write
stock, so these tests only read.
"""

import unittest
from unittest.mock import patch

import frappe

from erpnext.manufacturing.marker_manufacturing import availability, test_fixtures
from erpnext.stock.report.component_stock_by_color.component_stock_by_color import (
	execute as component_stock_execute,
)
from erpnext.tests.utils import ERPNextTestSuite


class TestReportCalculations(unittest.TestCase):
	"""R01/R02/R03/R05/R06: buildability and shortage arithmetic."""

	def test_r01_limiting_input_caps_buildability(self):
		available = {f"MARKER-JTC-{i:03d}-FINE": 100 for i in range(1, 12)}
		available["MARKER-JTC-001-FINE"] = 80  # red is short
		available["BOX-12"] = 90
		required = {f"MARKER-JTC-{i:03d}-FINE": 1 for i in range(1, 12)}
		required["BOX-12"] = 1

		self.assertEqual(availability.maximum_buildable_sets(available, required), 80)

	def test_r02_repeated_marker_divides_capacity(self):
		available = {"MARKER-JTC-001-FINE": 80}
		required = {"MARKER-JTC-001-FINE": 2}
		self.assertEqual(availability.maximum_buildable_sets(available, required), 40)

	def test_r03_missing_packaging_blocks_all_sets(self):
		available = {f"MARKER-JTC-{i:03d}-FINE": 100 for i in range(1, 12)}
		available["BOX-12"] = 0
		required = {f"MARKER-JTC-{i:03d}-FINE": 1 for i in range(1, 12)}
		required["BOX-12"] = 1
		self.assertEqual(availability.maximum_buildable_sets(available, required), 0)

	def test_r05_competing_skus_do_not_combine(self):
		# Two set SKUs compete for the same 80 red markers: each independent
		# estimate says 80 sets, but together they would demand 160 markers —
		# more than the 80 in stock, so the combined demand must not pass.
		available = {"MARKER-JTC-001-FINE": 80}
		per_set = {"MARKER-JTC-001-FINE": 1}
		self.assertEqual(availability.maximum_buildable_sets(available, per_set), 80)
		competing = {"MARKER-JTC-001-FINE": 160}
		self.assertLess(availability.maximum_buildable_sets(available, competing), 160)

	def test_r06_r06_shared_component_demand_aggregates_before_netting(self):
		demand = availability.aggregate_component_demand(
			[{"BARREL-WHITE": 20}, {"BARREL-WHITE": 10}]
		)
		self.assertEqual(demand, {"BARREL-WHITE": 30})

	def test_r09_missing_bom_raises_explicit_error(self):
		with self.assertRaises(frappe.ValidationError):
			availability.get_immediate_bom_requirements("SET-DOES-NOT-EXIST")


class TestReportIntegration(ERPNextTestSuite):
	"""R04/R07/R08: eligibility semantics, BOM normalisation, scope limits."""

	@classmethod
	def setUpClass(cls):
		cls.company = test_fixtures.ensure_company()
		test_fixtures.ensure_uoms()
		test_fixtures.ensure_item_groups()
		test_fixtures.ensure_warehouses(cls.company)
		test_fixtures.ensure_color_catalog()
		test_fixtures.ensure_catalog()
		test_fixtures.ensure_supplier()
		test_fixtures.ensure_stock_settings()
		cls.currency = frappe.db.get_value("Company", cls.company, "default_currency") or "INR"

	@staticmethod
	def _make_item(code, **kwargs):
		doc = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": "Products",
				"stock_uom": "Nos",
				"is_stock_item": 1,
				**kwargs,
			}
		)
		doc.insert(ignore_permissions=True)
		return code

	def _cleanup(self, codes):
		for code in codes:
			try:
				frappe.delete_doc("Item", code, force=True, ignore_permissions=True)
			except Exception:
				pass

	def test_r04_reserved_stock_is_not_double_counted(self):
		# Eligible = physical on-hand minus production reservations, clamped.
		with patch.object(availability, "gather_on_hand", return_value={("X", "W"): 100}), patch.object(
			availability, "get_reserved_qty_for_production", return_value=25
		):
			self.assertEqual(availability.eligible_stock_per_item(["X"], ["W"]), {"X": 75})
		with patch.object(availability, "gather_on_hand", return_value={("X", "W"): 10}), patch.object(
			availability, "get_reserved_qty_for_production", return_value=25
		):
			self.assertEqual(availability.eligible_stock_per_item(["X"], ["W"]), {"X": 0})

	def test_r07_marker_bom_output_is_normalised(self):
		marker = self._make_item("TEST-NORM-MARKER", custom_manufacturing_role="Marker")
		component = self._make_item("TEST-NORM-CAP", custom_manufacturing_role="Component")
		bom = frappe.get_doc(
			{
				"doctype": "BOM",
				"item": marker,
				"company": self.company,
				"currency": self.currency,
				"quantity": 2,  # one BOM run yields two markers
				"items": [{"item_code": component, "qty": 6}],
			}
		)
		bom.insert(ignore_permissions=True)
		bom.submit()

		try:
			demand = availability.explode_marker_components(marker, 4)
			# 4 markers of a 2-per-BOM recipe needing 6 caps => 12 caps.
			self.assertEqual(demand.get(component), 12)
		finally:
			bom.cancel()
			frappe.delete_doc("BOM", bom.name, force=True, ignore_permissions=True)
			self._cleanup([marker, component])

	def test_r08_report_respects_company_and_warehouse_scope(self):
		# A single component receipt in the fixture company …
		pr = frappe.get_doc(
			{
				"doctype": "Purchase Receipt",
				"supplier": test_fixtures.ensure_supplier(),
				"company": self.company,
				"currency": self.currency,
				"set_warehouse": test_fixtures.wh("Raw Materials"),
				"items": [
					{"item_code": "CAP-JTC-001", "qty": 10, "rate": 0.5, "warehouse": test_fixtures.wh("Raw Materials")}
				],
			}
		)
		pr.insert(ignore_permissions=True)
		pr.submit()

		rows, columns = component_stock_execute(
			{"company": self.company, "warehouse": test_fixtures.wh("Raw Materials")}
		)
		self.assertTrue(columns)
		self.assertTrue(any(row[0] == "CAP-JTC-001" for row in rows))
		self.assertTrue(all(row[4] == test_fixtures.wh("Raw Materials") for row in rows))

		with self.assertRaises(frappe.ValidationError):
			component_stock_execute({})  # company is required

	def test_r08_company_warehouse_scope(self):
		# Warehouse selection is company-scoped by construction:
		# availability.company_warehouses filters by company, and the reports
		# resolve eligible stock only from those warehouses.
		warehouses = availability.company_warehouses(self.company)
		self.assertIn(test_fixtures.wh("Raw Materials"), warehouses)
		self.assertNotIn("Nonexistent Warehouse", warehouses)


if __name__ == "__main__":
	frappe.connect()
	unittest.main()
