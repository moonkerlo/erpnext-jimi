# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""Stable domain error contracts for the JIMI API surface (Step 04 §1-§2).

Errors surface as frappe.ValidationError subclasses carrying a machine-readable
``code`` attribute plus a ``[CODE]`` message prefix, so transports never leak
raw SQL or tracebacks to end users.
"""

import frappe
from frappe import _


class JimiCodes:
	"""Contract codes frozen by JIMI-003 (see reports contract bundle §1)."""

	VALIDATION = "JIMI_VALIDATION"
	SCOPE_DENIED = "JIMI_SCOPE_DENIED"
	REQUEST_CONFLICT = "JIMI_REQUEST_CONFLICT"
	STALE_REVISION = "JIMI_STALE_REVISION"


class JimiError(frappe.ValidationError):
	def __init__(self, code: str, message: str):
		self.code = code
		super().__init__(_("[{0}] {1}").format(code, message))


def jimi_error(code: str, message: str):
	raise JimiError(code, message)
