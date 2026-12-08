# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

from frappe.model.document import Document


class ColorSpecification(Document):
	def validate(self):
		self.color_code = (self.color_code or "").strip()
		self.color_name = (self.color_name or "").strip()
