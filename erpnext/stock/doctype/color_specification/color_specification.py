# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

import frappe
from frappe.model.document import Document


class ColorSpecification(Document):
	def validate(self):
		self.color_code = (self.color_code or "").strip()
		self.color_name = (self.color_name or "").strip()

	def on_update(self):
		self.refresh_derived_item_color_fields()

	def refresh_derived_item_color_fields(self):
		"""Keep derived Item color fields in sync when code or family change."""
		before = self.get_doc_before_save()
		if not before:
			return
		if before.color_code == self.color_code and before.color_family == self.color_family:
			return

		for item_name in frappe.get_all(
			"Item",
			filters={"custom_color_specification": self.name},
			pluck="name",
		):
			frappe.db.set_value(
				"Item",
				item_name,
				{
					"custom_color_code": self.color_code,
					"custom_color_family": self.color_family,
				},
				update_modified=False,
			)
			frappe.clear_document_cache("Item", item_name)
