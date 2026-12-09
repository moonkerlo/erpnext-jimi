# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ColorSpecification(Document):
	def validate(self):
		self.color_code = (self.color_code or "").strip()
		self.color_name = (self.color_name or "").strip()
		self.validate_color_identity()

	def validate_color_identity(self):
		"""Protect the color identity of a Color Specification in use.

		The color code is the document name (autoname) and the physical
		identity of the color. Once a specification is referenced by a Color
		attribute value mapping or by an Item, it must not be repurposed for
		a different color; create a new specification and map a new color
		value/variant to correct it. Unused specifications may still be
		renamed (handled in :meth:`on_update`).
		"""
		before = self.get_doc_before_save()
		if not before or before.color_code == self.color_code:
			return

		if self._is_in_use():
			frappe.throw(
				_(
					"Color Code {0} is in use and can no longer be changed. Create a new Color Specification for the new identity."
				).format(frappe.bold(before.color_code)),
				title=_("Color Identity In Use"),
			)

	def _is_in_use(self):
		name = self.name or self.color_code
		if frappe.db.exists("Item Attribute Value", {"custom_color_specification": name}):
			return True
		return bool(frappe.db.exists("Item", {"custom_color_specification": name}))

	def on_update(self):
		self.rename_to_color_code()
		self.refresh_derived_item_color_fields()

	def rename_to_color_code(self):
		"""Keep an unused document's name aligned with its (freely editable)
		color code so links can never point at a stale identity."""
		if self.name != self.color_code:
			self.name = (
				frappe.rename_doc(
					"Color Specification",
					self.name,
					self.color_code,
					merge=False,
					ignore_permissions=True,
				)
				or self.color_code
			)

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
