# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt
"""Request-envelope contracts shared by all JIMI api modules (Step 04 §2).

Pure validators with no side effects and no DB access: UUID request ids,
expected-revision checks and bounded pagination used by every endpoint.
"""

import re

from frappe.utils import cint

from .errors import JimiCodes, jimi_error

UUID_RE = re.compile(
	r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

LIST_LIMIT_DEFAULT = 50
LIST_LIMIT_MAX = 100


def validate_request_id(request_id):
	if not request_id or not UUID_RE.match(str(request_id)):
		jimi_error(JimiCodes.VALIDATION, "request_id must be a UUID")
	return str(request_id)


def validate_expected_revision(expected, current):
	try:
		expected = int(expected)
	except (TypeError, ValueError):
		jimi_error(JimiCodes.VALIDATION, "expected_revision must be an integer")
	if expected != cint(current):
		jimi_error(JimiCodes.STALE_REVISION, "document revision changed; reload and retry")
	return expected


def bounded_limit(limit):
	try:
		limit = int(limit)
	except (TypeError, ValueError):
		limit = LIST_LIMIT_DEFAULT
	return max(1, min(limit, LIST_LIMIT_MAX))
