# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

"""Step-02 inventory acceptance tests (S01–S07).

Exercises receipts, transfers, measured-UOM valuation, excluded scrap
locations, negative-stock rejection, the standard role boundary and
cancellation reversal against the deterministic demo catalog from
``test_fixtures``. All assertions are delta-based so repeated runs on the
same site stay valid. The stock engine itself is standard ERPNext; colors
remain Item metadata, not a stock dimension.
"""

import frappe

from erpnext.manufacturing.marker_manufacturing import test_fixtures
from erpnext.stock.doctype.stock_entry.stock_entry_utils import make_stock_entry
from erpnext.tests.utils import ERPNextTestSuite

SCRAP = test_fixtures.wh("Scrap / Rejected")


class TestInventorySetup(ERPNextTestSuite):
	@classmethod
	def setUpClass(cls):
		super().setUpClass() if hasattr(super(), "setUpClass") else None
		cls.company = test_fixtures.ensure_company()
		test_fixtures.ensure_uoms()
		test_fixtures.ensure_item_groups()
		test_fixtures.ensure_warehouses(cls.company)
		test_fixtures.ensure_color_catalog()
		test_fixtures.ensure_catalog()
		test_fixtures.ensure_supplier()
		test_fixtures.ensure_stock_settings()

	def bin_qty(self, item_code, warehouse):
		return frappe.db.get_value(
			"Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"
		) or 0

	def _item_code(self, prefix, index=1, suffix=""):
		return f"{prefix}-{test_fixtures.COLOR_CODE_PREFIX}-{index:03d}{suffix}"

	def _purchase_receipt(self, item_code, qty, warehouse, rate=1.0):
		currency = frappe.db.get_value("Company", self.company, "default_currency") or "INR"
		conversion_rate = 1
		if frappe.db.has_column("Currency", "exchange_rate"):
			conversion_rate = frappe.db.get_value("Currency", currency, "exchange_rate") or 1
		pr = frappe.get_doc(
			{
				"doctype": "Purchase Receipt",
				"supplier": test_fixtures.ensure_supplier(),
				"company": self.company,
				"currency": currency,
				"conversion_rate": conversion_rate,
				"set_warehouse": warehouse,
				"items": [
					{
						"item_code": item_code,
						"qty": qty,
						"rate": rate,
						"warehouse": warehouse,
					}
				],
			}
		)
		pr.insert(ignore_permissions=True)
		pr.submit()
		return pr

	# --- S01 ---------------------------------------------------------------

	def test_s01_receive_caps_with_independent_balances(self):
		red = self._item_code("CAP", 1)
		blue = self._item_code("CAP", 2)
		warehouse = test_fixtures.wh("Raw Materials")

		before = {item: self.bin_qty(item, warehouse) for item in (red, blue)}
		for item in (red, blue):
			self._purchase_receipt(item, 1000, warehouse)

		for item in (red, blue):
			self.assertEqual(self.bin_qty(item, warehouse), before[item] + 1000)

		# Color is item metadata, not a stock dimension: separate items and
		# independent balances; the Stock Ledger reconciles with the Bin.
		self.assertNotEqual(red, blue)
		for item in (red, blue):
			ledger_qty = (
				frappe.db.sql(
					"""select coalesce(sum(actual_qty), 0)
					from `tabStock Ledger Entry`
					where item_code = %s and warehouse = %s and is_cancelled = 0""",
					(item, warehouse),
				)[0][0]
				or 0
			)
			self.assertEqual(ledger_qty, self.bin_qty(item, warehouse))

	# --- S02 ---------------------------------------------------------------

	def test_s02_transfer_caps_to_wip(self):
		red = self._item_code("CAP", 1)
		blue = self._item_code("CAP", 2)
		# Each test runs in its own rolled-back transaction: heat its own stock.
		self._purchase_receipt(red, 200, test_fixtures.wh("Raw Materials"))
		before_red_source = self.bin_qty(red, test_fixtures.wh("Raw Materials"))
		before_red_wip = self.bin_qty(red, test_fixtures.wh("Marker WIP"))
		before_blue_source = self.bin_qty(blue, test_fixtures.wh("Raw Materials"))

		make_stock_entry(
			item_code=red,
			qty=100,
			company=self.company,
			from_warehouse=test_fixtures.wh("Raw Materials"),
			to_warehouse=test_fixtures.wh("Marker WIP"),
		)

		self.assertEqual(self.bin_qty(red, test_fixtures.wh("Raw Materials")), before_red_source - 100)
		self.assertEqual(self.bin_qty(red, test_fixtures.wh("Marker WIP")), before_red_wip + 100)
		self.assertEqual(self.bin_qty(blue, test_fixtures.wh("Raw Materials")), before_blue_source)

	# --- S03 ---------------------------------------------------------------

	def test_s03_ink_receipt_uses_measured_uom_and_valuation(self):
		ink = self._item_code("INK", 3)
		warehouse = test_fixtures.wh("Ink Store")
		before = self.bin_qty(ink, warehouse)

		self._purchase_receipt(ink, 500, warehouse, rate=2.0)

		# Bin quantity is in the stock UOM (measured millilitres).
		self.assertEqual(self.bin_qty(ink, warehouse), before + 500)
		valuation_rate = frappe.db.sql(
			"""select valuation_rate from `tabStock Ledger Entry`
			where item_code = %s and warehouse = %s and is_cancelled = 0
			order by posting_date desc, posting_time desc, name desc limit 1""",
			(ink, warehouse),
		)[0][0]
		self.assertEqual(valuation_rate, 2.0)

	# --- S04 ---------------------------------------------------------------

	def test_s04_scrap_move_is_tracked_separately(self):
		red = self._item_code("CAP", 1)
		self._purchase_receipt(red, 100, test_fixtures.wh("Raw Materials"))
		before_scrap = self.bin_qty(red, SCRAP)
		before_source = self.bin_qty(red, test_fixtures.wh("Raw Materials"))

		make_stock_entry(
			item_code=red,
			qty=50,
			company=self.company,
			from_warehouse=test_fixtures.wh("Raw Materials"),
			to_warehouse=SCRAP,
		)

		self.assertEqual(self.bin_qty(red, SCRAP), before_scrap + 50)
		self.assertEqual(self.bin_qty(red, test_fixtures.wh("Raw Materials")), before_source - 50)
		# Exclusion from future buildability reports is asserted in the
		# reporting step; here the rejected stock has its own tracked location.

	# --- S05 ---------------------------------------------------------------

	def test_s05_negative_stock_is_rejected(self):
		settings = frappe.get_single("Stock Settings")
		self.assertFalse(settings.allow_negative_stock)

		blue = self._item_code("CAP", 2)
		on_hand = self.bin_qty(blue, test_fixtures.wh("Raw Materials"))
		self.assertGreaterEqual(on_hand, 0)

		with self.assertRaises(frappe.ValidationError):
			make_stock_entry(
				item_code=blue,
				qty=on_hand + 500,
				company=self.company,
				from_warehouse=test_fixtures.wh("Raw Materials"),
				to_warehouse=test_fixtures.wh("Marker WIP"),
			)

	# --- S06 ---------------------------------------------------------------

	def test_s06_restricted_user_role_boundary(self):
		email = "stock.role.check@jimi.example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": "Stock",
					"last_name": "Rolecheck",
				}
			).insert(ignore_permissions=True)

		user = frappe.get_doc("User", email)
		user.roles = []
		user.append("roles", {"role": "Stock User"})
		user.save(ignore_permissions=True)

		red = self._item_code("CAP", 1)
		self._purchase_receipt(red, 100, test_fixtures.wh("Raw Materials"))

		try:
			frappe.set_user(email)

			# Stock User may receive/transfer stock ...
			make_stock_entry(
				item_code=red,
				qty=5,
				company=self.company,
				from_warehouse=test_fixtures.wh("Raw Materials"),
				to_warehouse=test_fixtures.wh("Marker WIP"),
			)

			# ... but may not edit master data ...
			item = frappe.get_doc("Item", "BARREL-WHITE")
			item.description = "Edited by restricted stock user"
			with self.assertRaises(frappe.PermissionError):
				item.save()

			# ... nor make stock adjustments (Stock Manager only).
			with self.assertRaises(frappe.PermissionError):
				frappe.get_doc(
					{
						"doctype": "Stock Reconciliation",
						"company": self.company,
						"purpose": "Stock Reconciliation",
					}
				).insert()
		finally:
			frappe.set_user("Administrator")

	# --- S07 ---------------------------------------------------------------

	def test_s07_cancel_receipt_reverses_stock(self):
		green = self._item_code("CAP", 4)
		warehouse = test_fixtures.wh("Raw Materials")
		before = self.bin_qty(green, warehouse)

		pr = self._purchase_receipt(green, 100, warehouse, rate=1.5)
		self.assertEqual(self.bin_qty(green, warehouse), before + 100)

		pr.cancel()
		self.assertEqual(pr.docstatus, 2)
		self.assertEqual(self.bin_qty(green, warehouse), before)
