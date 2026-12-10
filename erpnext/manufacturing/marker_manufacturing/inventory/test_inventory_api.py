# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""JIMI-016 contract tests: scoped movements, idempotency, count lifecycle.

Runs on real submitted documents with restricted users (Step 04 §3): scope
denials, request-key conflicts, count staleness and the native reconciliation
handoff. The throwaway bench site hosts the run.
"""

import uuid

import frappe
from erpnext.tests.utils import ERPNextTestSuite

from erpnext.manufacturing.marker_manufacturing.api import catalog, inventory, warehouse
from erpnext.manufacturing.marker_manufacturing.common.errors import JimiCodes, JimiError


class TestInventoryAPIContracts(ERPNextTestSuite):
	def setUp(self):
		self.suffix = uuid.uuid4().hex[:6].upper()
		self.company = frappe.get_all("Company", limit=1, pluck="name")[0]
		self.wh_in = self._warehouse(1)
		self.wh_out = self._warehouse(2)
		self.item = f"IT-API-{self.suffix}"
		grp = "Products" if frappe.db.exists("Item Group", "Products") else frappe.get_all("Item Group", {"is_group": 0}, limit=1, pluck="name")[0]
		frappe.get_doc(
			{"doctype": "Item", "item_code": self.item, "item_name": f"API Test {self.suffix}",
			 "item_group": grp, "stock_uom": "Nos", "is_stock_item": 1}
		).insert(ignore_permissions=True)
		self.worker = self._user("JIMI Warehouse", "Stock Manager")
		self.reviewer = self._user("JIMI Admin", "Stock Manager")
		self._assign(self.worker, [self.wh_in, self.wh_out],
					 "stock.read,movement.read,movement.execute,count.read,count.enter")
		self._assign(self.reviewer, [self.wh_in, self.wh_out],
					 "count.read,count.review,movement.read,stock.read")

	def tearDown(self):
		for email in (getattr(self, "worker", None), getattr(self, "reviewer", None)):
			if not email:
				continue
			for dt, flt in (("JIMI Access Assignment", {"user": email}), ("JIMI Request", {"actor": email})):
				try:
					for name in frappe.get_all(dt, filters=flt, pluck="name"):
						frappe.delete_doc(dt, name, force=True, ignore_permissions=True)
				except Exception:
					pass
			try:
				frappe.delete_doc("User", email, ignore_permissions=True)
			except Exception:
				pass

	def _warehouse(self, idx):
		return frappe.get_doc(
			{"doctype": "Warehouse", "warehouse_name": f"IT-{idx}-{self.suffix}", "company": self.company}
		).insert(ignore_permissions=True).name

	def _user(self, jimi_role, native_role):
		email = f"it-api-{uuid.uuid4().hex[:8].lower()}@example.com"
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "IT", "last_name": "API",
			 "enabled": 1, "roles": [{"role": jimi_role}, {"role": native_role}]}
		).insert(ignore_permissions=True)
		return email

	def _assign(self, user, warehouses, capabilities):
		frappe.get_doc(
			{"doctype": "JIMI Access Assignment", "user": user, "company": self.company,
			 "warehouses": ",".join(warehouses), "capabilities": capabilities, "enabled": 1}
		).insert(ignore_permissions=True)

	def test_scoped_receipt_issue_and_idempotent_replay(self):
		rid = str(uuid.uuid4())
		payload = {"company": self.company, "purpose": "Material Receipt",
				   "target_warehouse": self.wh_in, "lines": [{"item_code": self.item, "qty": 10}]}
		frappe.set_user(self.worker)
		try:
			res = warehouse.submit_movement(payload, request_id=rid)
			self.assertEqual(res["docstatus"], 1)
			replay = warehouse.submit_movement(payload, request_id=rid)
			self.assertEqual(replay["name"], res["name"])  # same document, never a duplicate
			warehouse.submit_movement(
				{"company": self.company, "purpose": "Material Issue",
				 "source_warehouse": self.wh_in, "lines": [{"item_code": self.item, "qty": 4}]},
				request_id=str(uuid.uuid4()))
			balances = [r for r in inventory.stock_balance(company=self.company)["rows"] if r["item_code"] == self.item]
			self.assertEqual(sum(b["actual_qty"] for b in balances), 6.0)
		finally:
			frappe.set_user("Administrator")

	def test_search_and_catalog_reads_are_open_and_bounded(self):
		frappe.set_user(self.worker)
		try:
			seen = catalog.search_items(q=self.item)
			self.assertTrue(any(r["item_code"] == self.item for r in seen["rows"]))
		finally:
			frappe.set_user("Administrator")

	def test_scope_and_payload_denials(self):
		frappe.set_user(self.worker)
		try:
			with self.assertRaises(JimiError):  # warehouse outside assignment
				warehouse.submit_movement(
					{"company": self.company, "purpose": "Material Receipt",
					 "target_warehouse": self._warehouse(9), "lines": [{"item_code": self.item, "qty": 1}]},
					request_id=str(uuid.uuid4()))
			with self.assertRaises(JimiError):  # other company
				warehouse.preview_movement(
					{"company": "NoSuch Co", "purpose": "Material Receipt",
					 "target_warehouse": self.wh_in, "lines": [{"item_code": self.item, "qty": 1}]})
			with self.assertRaises(JimiError):  # zero qty
				warehouse.preview_movement(
					{"company": self.company, "purpose": "Material Receipt",
					 "target_warehouse": self.wh_in, "lines": [{"item_code": self.item, "qty": 0}]})
			with self.assertRaises(JimiError):  # unsupported purpose
				warehouse.preview_movement(
					{"company": self.company, "purpose": "Material Expulsion",
					 "target_warehouse": self.wh_in, "lines": [{"item_code": self.item, "qty": 1}]})
			with self.assertRaises(JimiError):  # insufficient stock for issue
				warehouse.submit_movement(
					{"company": self.company, "purpose": "Material Issue",
					 "source_warehouse": self.wh_out, "lines": [{"item_code": self.item, "qty": 5}]},
					request_id=str(uuid.uuid4()))
		finally:
			frappe.set_user("Administrator")

	def test_request_conflict_and_status_probe(self):
		rid = str(uuid.uuid4())
		payload = {"company": self.company, "purpose": "Material Receipt",
				   "target_warehouse": self.wh_in, "lines": [{"item_code": self.item, "qty": 3}]}
		frappe.set_user(self.worker)
		try:
			warehouse.submit_movement(payload, request_id=rid)
			with self.assertRaises(JimiError) as ctx:  # same key, different payload
				warehouse.submit_movement(
					{**payload, "lines": [{"item_code": self.item, "qty": 4}]}, request_id=rid)
			self.assertEqual(ctx.exception.code, JimiCodes.REQUEST_CONFLICT)
			status = warehouse.request_status("warehouse.submit_movement", rid)
			self.assertTrue(status["confirmed"])
			self.assertEqual(status["reference"]["doctype"], "Stock Entry")
			other = warehouse.request_status("warehouse.submit_movement", str(uuid.uuid4()))
			self.assertFalse(other["confirmed"])  # never another user's record / unknown key
		finally:
			frappe.set_user("Administrator")

	def test_count_lifecycle_with_staleness_guard(self):
		frappe.set_user(self.worker)
		try:
			count = warehouse.save_count(
				self.company, self.wh_in, [{"item_code": self.item, "counted_qty": 20}],
				request_id=str(uuid.uuid4()))
			name = count["name"]
			self.assertEqual(warehouse.count_detail(name)["status"], "Draft")
			frappe.set_user(self.reviewer)
			returned = warehouse.return_count(name, reason="recount", request_id=str(uuid.uuid4()))
			self.assertEqual(returned["status"], "Returned")
			frappe.set_user(self.worker)
			fresh = warehouse.save_count(
				self.company, self.wh_in, [{"item_code": self.item, "counted_qty": 25}],
				request_id=str(uuid.uuid4()))
			# an intervening movement (within the worker's own scope) makes it stale
			warehouse.submit_movement(
				{"company": self.company, "purpose": "Material Receipt",
				 "target_warehouse": self.wh_in, "lines": [{"item_code": self.item, "qty": 5}]},
				request_id=str(uuid.uuid4()))
			frappe.set_user(self.reviewer)
			with self.assertRaises(JimiError) as ctx:
				warehouse.approve_count(fresh["name"], request_id=str(uuid.uuid4()))
			self.assertEqual(ctx.exception.code, JimiCodes.STALE_REVISION)
			frappe.set_user(self.worker)
			resync = warehouse.save_count(
				self.company, self.wh_in, [{"item_code": self.item, "counted_qty": 30}],
				request_id=str(uuid.uuid4()))
			frappe.set_user(self.reviewer)
			approved = warehouse.approve_count(resync["name"], request_id=str(uuid.uuid4()))
			self.assertTrue(approved["reconciliation"])
			doc = frappe.get_doc("Stock Reconciliation", approved["reconciliation"])
			self.assertEqual(doc.docstatus, 1)
			balances = [r for r in inventory.stock_balance(company=self.company)["rows"] if r["item_code"] == self.item]
			self.assertEqual(sum(b["actual_qty"] for b in balances), 30.0)
		finally:
			frappe.set_user("Administrator")
