# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""Atomic request-idempotency seam for every mutating JIMI endpoint (Step 04 §2).

claim/commit runs inside the caller's business transaction: a pending record
vanishes with the transaction on failure and the commit reference is stamped
in the same transaction as the domain document — no manual commits. The
unique request_id gives DB-level race protection; a duplicate insert is
re-read and treated as replay or conflict.
"""

import hashlib
import json

import frappe

from ..common.contracts import validate_request_id
from ..common.errors import JimiCodes, jimi_error



def payload_hash(operation, payload):
	canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
	return hashlib.sha256(f"{operation}|{canonical}".encode()).hexdigest()


def claim_or_read_request(actor, operation, request_id, company=None, payload=None):
	"""Return ``(record, replayed)``; raises on a conflicting payload.

	``replayed`` is True when a persisted record for this request_id already
	exists: the caller must re-authorize and return the committed result or
	the current state, and must not treat the payload as new work.
	"""
	request_id = validate_request_id(request_id)
	digest = payload_hash(operation, payload) if payload is not None else ""
	fields = [
		"name", "actor", "operation", "payload_hash", "status",
		"result_doctype", "result_name",
	]
	existing = frappe.db.get_value("JIMI Request", {"request_id": request_id}, fields, as_dict=True)
	if existing:
		if str(existing.actor).lower() != str(actor).lower() or existing.operation != operation:
			jimi_error(JimiCodes.REQUEST_CONFLICT, "request_id is bound to another actor/operation")
		if digest and existing.payload_hash and existing.payload_hash != digest:
			jimi_error(JimiCodes.REQUEST_CONFLICT, "request_id was reused with a different payload")
		return existing, True

	try:
		record = frappe.get_doc(
			{
				"doctype": "JIMI Request",
				"request_id": request_id,
				"actor": actor,
				"operation": operation,
				"company": company,
				"payload_hash": digest,
				"status": "Pending",
			}
		)
		# actor is always the validated session user; link re-validation would
		# otherwise depend on the caller's User-read permissions.
		record.insert(ignore_links=True)
	except frappe.DuplicateEntryError:
		existing = frappe.db.get_value("JIMI Request", {"request_id": request_id}, fields, as_dict=True)
		if not existing:
			raise
		if str(existing.actor).lower() != str(actor).lower() or existing.operation != operation:
			jimi_error(JimiCodes.REQUEST_CONFLICT, "request_id is bound to another actor/operation")
		if digest and existing.payload_hash and existing.payload_hash != digest:
			jimi_error(JimiCodes.REQUEST_CONFLICT, "request_id was reused with a different payload")
		return existing, True
	return record, False


def commit_request(record, result_doctype, result_name):
	"""Stamp the committed domain reference inside the same transaction."""
	if not hasattr(record, "doctype"):
		record = frappe.get_doc("JIMI Request", record)
	record.status = "Committed"
	record.result_doctype = result_doctype
	record.result_name = result_name
	record.save()
	return record
