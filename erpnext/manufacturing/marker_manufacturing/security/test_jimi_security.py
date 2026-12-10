# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""JIMI-003 acceptance: scope/capability contracts and request-idempotency seam.

Covers the spec-level negative cases (two-company, revoked, multi-assignment
union, fail-closed unassigned) plus replay/conflict semantics against the real
JIMI Request doctype. Runs on the throwaway bench site.
"""

import uuid

import frappe
from erpnext.tests.utils import ERPNextTestSuite

from erpnext.manufacturing.marker_manufacturing.common.errors import JimiCodes, JimiError
from erpnext.manufacturing.marker_manufacturing.security import capabilities, requests as jimi_requests
from erpnext.manufacturing.marker_manufacturing.api import session as session_api


class TestJIMISecurityContracts(ERPNextTestSuite):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.suffix = uuid.uuid4().hex[:6].upper()
		cls.company_a = frappe.get_all("Company", limit=1, pluck="name")[0]
		if len(frappe.get_all("Company")) < 2:
			cls.company_b = frappe.get_doc(
				{"doctype": "Company", "company_name": f"JIMI Test Co {cls.suffix}"}
			).insert(ignore_permissions=True).name
		else:
			cls.company_b = frappe.get_all("Company", filters=[["name", "!=", cls.company_a]], limit=1, pluck="name")[0]
		cls.wh_a1 = cls._warehouse(cls.company_a, 1)
		cls.wh_a2 = cls._warehouse(cls.company_a, 2)
		cls.wh_b1 = cls._warehouse(cls.company_b, 1)

	@classmethod
	def _warehouse(cls, company, index):
		return frappe.get_doc(
			{
				"doctype": "Warehouse",
				"warehouse_name": f"JIMI-{company[:6]}-{index}-{cls.suffix}",
				"company": company,
			}
		).insert(ignore_permissions=True).name

	@classmethod
	def tearDownClass(cls):
		for email in getattr(cls, "test_emails", []):
			for doctype, filters in (
				("JIMI Access Assignment", {"user": email}),
				("JIMI Request", {"actor": email}),
			):
				try:
					for name in frappe.get_all(doctype, filters=filters, pluck="name"):
						frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
				except Exception:
					pass
			try:
				frappe.delete_doc("User", email, ignore_permissions=True)
			except Exception:
				pass
		super().tearDownClass()

	def _make_user(self, warehouses=None, capabilities_=None, company=None, extra_assignment=None):
		email = f"jimi-{uuid.uuid4().hex[:10].upper()}@example.com"
		self.__class__.test_emails = getattr(self.__class__, "test_emails", []) + [email]
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "JIMI",
				"last_name": "Contract",
				"enabled": 1,
				"roles": [{"role": "JIMI Warehouse"}],
			}
		)
		user.insert(ignore_permissions=True)
		company = company or self.company_a
		assignment = frappe.get_doc(
			{
				"doctype": "JIMI Access Assignment",
				"user": email,
				"company": company,
				"warehouses": ",".join(warehouses or []),
				"capabilities": capabilities_ or "",
				"enabled": 1,
			}
		)
		assignment.insert(ignore_permissions=True)
		if extra_assignment:
			extra_assignment = dict(extra_assignment)
			extra_assignment["warehouses"] = ",".join(extra_assignment.get("warehouses") or [])
			frappe.get_doc(dict({"doctype": "JIMI Access Assignment", "user": email}, **extra_assignment)).insert(
				ignore_permissions=True
			)
		return email

	def test_unassigned_user_fails_closed(self):
		email = self._make_user(warehouses=[], capabilities_="")
		# remove the default assignment to simulate an unassigned user
		for name in frappe.get_all("JIMI Access Assignment", filters={"user": email}, pluck="name"):
			frappe.delete_doc("JIMI Access Assignment", name, force=True, ignore_permissions=True)
		scope = capabilities.resolve_scope(email)
		self.assertEqual(scope["companies"], [])
		self.assertEqual(scope["warehouses"], [])
		self.assertEqual(scope["capabilities"], [])
		with self.assertRaises(JimiError) as ctx:
			capabilities.require_company(email, self.company_a)
		self.assertEqual(ctx.exception.code, JimiCodes.SCOPE_DENIED)

	def test_session_context_contract(self):
		email = self._make_user(warehouses=[self.wh_a1], capabilities_="stock.read,master.read")
		frappe.set_user(email)
		try:
			ctx = session_api.get_session_context()
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(ctx["user"], email)
		self.assertEqual(ctx["capabilities"], ["master.read", "stock.read"])
		self.assertEqual(ctx["companies"], [self.company_a])
		self.assertEqual(ctx["warehouses"], [self.wh_a1])

	def test_two_company_scope_isolation(self):
		email = self._make_user(warehouses=[self.wh_a1, self.wh_a2], capabilities_="stock.read")
		capabilities.require_company(email, self.company_a)
		with self.assertRaises(JimiError) as ctx:
			capabilities.require_company(email, self.company_b)
		self.assertEqual(ctx.exception.code, JimiCodes.SCOPE_DENIED)
		# warehouse from the other company is out of scope too
		with self.assertRaises(JimiError):
			capabilities.require_warehouse(email, self.wh_b1)
		# one-sided transfer is rejected; both-sides authorized transfer passes
		with self.assertRaises(JimiError):
			capabilities.require_transfer(email, self.wh_a1, self.wh_b1)
		capabilities.require_transfer(email, self.wh_a1, self.wh_a2)
		capabilities.require_capability(email, "stock.read")
		with self.assertRaises(JimiError):
			capabilities.require_capability(email, "valuation.read")

	def test_revoked_assignment_denies_immediately(self):
		email = self._make_user(warehouses=[self.wh_a1, self.wh_a2], capabilities_="stock.read")
		capabilities.require_company(email, self.company_a)
		for name in frappe.get_all("JIMI Access Assignment", filters={"user": email}, pluck="name"):
			doc = frappe.get_doc("JIMI Access Assignment", name)
			doc.enabled = 0
			doc.save(ignore_permissions=True)
		self.assertEqual(capabilities.resolve_scope(email)["companies"], [])
		with self.assertRaises(JimiError):
			capabilities.require_capability(email, "stock.read")

	def test_multi_assignment_union_and_role_change(self):
		email = self._make_user(
			warehouses=[self.wh_a1], capabilities_="stock.read",
			extra_assignment={"company": self.company_b, "warehouses": [self.wh_b1], "capabilities": "count.enter"},
		)
		scope = capabilities.resolve_scope(email)
		self.assertEqual(sorted(scope["companies"]), sorted([self.company_a, self.company_b]))
		self.assertEqual(sorted(scope["warehouses"]), sorted([self.wh_a1, self.wh_b1]))
		self.assertEqual(scope["capabilities"], ["count.enter", "stock.read"])
		# live role/capability change is reflected without caching
		for name in frappe.get_all("JIMI Access Assignment", filters={"user": email, "company": self.company_a}, pluck="name"):
			doc = frappe.get_doc("JIMI Access Assignment", name)
			doc.capabilities = "movement.execute"
			doc.save(ignore_permissions=True)
		self.assertEqual(capabilities.resolve_scope(email)["capabilities"], ["count.enter", "movement.execute"])

	def test_unknown_capability_tokens_are_quarantined(self):
		email = self._make_user(warehouses=[], capabilities_="stock.read,bogus.cap")
		scope = capabilities.resolve_scope(email)
		self.assertEqual(scope["capabilities"], ["stock.read"])
		self.assertEqual(scope["unknown_capabilities"], ["bogus.cap"])

	def test_request_replay_conflict_and_commit(self):
		email = self._make_user(warehouses=[self.wh_a1], capabilities_="movement.execute")
		request_id = str(uuid.uuid4())
		payload = {"item": "CAP-JTC-001", "qty": 5}
		record, replayed = jimi_requests.claim_or_read_request(
			email, "test.movement", request_id, company=self.company_a, payload=payload
		)
		self.assertFalse(replayed)
		self.assertEqual(record.status, "Pending")
		# identical retry returns the very same record, never a duplicate
		again, replayed = jimi_requests.claim_or_read_request(
			email, "test.movement", request_id, company=self.company_a, payload=payload
		)
		self.assertTrue(replayed)
		self.assertEqual(again.name, record.name)
		self.assertEqual(
			frappe.db.count("JIMI Request", {"request_id": request_id}), 1
		)
		# different payload under the same id conflicts
		with self.assertRaises(JimiError) as ctx:
			jimi_requests.claim_or_read_request(
				email, "test.movement", request_id, company=self.company_a, payload={"qty": 6}
			)
		self.assertEqual(ctx.exception.code, JimiCodes.REQUEST_CONFLICT)
		# different actor under the same id conflicts
		other = self._make_user(warehouses=[], capabilities_="")
		with self.assertRaises(JimiError):
			jimi_requests.claim_or_read_request(other, "test.movement", request_id, company=self.company_a, payload=payload)
		# commit stamps the domain reference inside the same record
		committed = jimi_requests.commit_request(record.name, "Stock Entry", "MAT-STE-00001")
		self.assertEqual(committed.status, "Committed")
		self.assertEqual(committed.result_name, "MAT-STE-00001")
		final, replayed = jimi_requests.claim_or_read_request(
			email, "test.movement", request_id, company=self.company_a, payload=payload
		)
		self.assertTrue(replayed)
		self.assertEqual(final.status, "Committed")

	def test_request_id_contract(self):
		with self.assertRaises(JimiError) as ctx:
			jimi_requests.claim_or_read_request("x@y.z", "test.op", "not-a-uuid")
		self.assertEqual(ctx.exception.code, JimiCodes.VALIDATION)
