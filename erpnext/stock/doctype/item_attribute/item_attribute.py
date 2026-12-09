# Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors and contributors
# For license information, please see license.txt


import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from erpnext.controllers.item_variant import (
	InvalidItemAttributeValueError,
	update_variant_attribute_values,
	update_variant_item_codes_for_abbr_renames,
	validate_is_incremental,
	validate_item_attribute_value,
)


class ItemAttributeIncrementError(frappe.ValidationError):
	pass


class ItemAttribute(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from erpnext.stock.doctype.item_attribute_value.item_attribute_value import ItemAttributeValue

		attribute_name: DF.Data
		disabled: DF.Check
		from_range: DF.Float
		increment: DF.Float
		item_attribute_values: DF.Table[ItemAttributeValue]
		numeric_values: DF.Check
		to_range: DF.Float
	# end: auto-generated types

	def validate(self):
		frappe.flags.attribute_values = None
		self.validate_numeric_change()
		self.validate_numeric()
		self.validate_duplication()
		self.validate_color_specification_mappings()

	def validate_color_specification_mappings(self):
		"""Enforce the greenfield color identity rules on the universal Color attribute.

		- Color Specification mappings belong to the ``Color`` attribute only.
		- Every Color value must carry an explicit, existing mapping; the Item
		  resolver no longer has a legacy fallback for unmapped values.
		- A mapping may only point to an active specification when it is being
		  (re)defined. Deactivating a specification afterwards must not block
		  unrelated saves of this attribute.
		- Once a variant uses a value, its mapping is frozen: changing or
		  clearing it would silently relabel existing stock. Correct a used
		  mapping by creating a new color value and variant; unused mappings
		  may still be corrected freely.
		"""
		if self.attribute_name != "Color":
			if any(row.custom_color_specification for row in self.item_attribute_values):
				frappe.throw(
					_("The Color Specification mapping is only allowed on the values of the Color attribute."),
					title=_("Invalid Color Mapping"),
				)
			return

		if self.numeric_values:
			frappe.throw(
				_("The universal Color attribute must use named color values, not a numeric range."),
				title=_("Invalid Color Attribute Configuration"),
			)

		before = self.get_doc_before_save()
		previous_mappings = (
			{row.attribute_value: row.custom_color_specification for row in before.item_attribute_values}
			if before
			else {}
		)
		changed = any(
			previous_mappings.get(row.attribute_value) != row.custom_color_specification
			for row in self.item_attribute_values
		)
		in_use_values = {row.value for row in self.get_variants_using_attribute()} if changed else set()

		for row in self.item_attribute_values:
			mapping_changed = (
				previous_mappings.get(row.attribute_value) != row.custom_color_specification
			)
			if mapping_changed and row.attribute_value in in_use_values:
				frappe.throw(
					_(
						"The Color Specification mapping of Color value {0} can no longer be changed because variants use this value. Create a new color value and variant to correct it."
					).format(frappe.bold(row.attribute_value)),
					title=_("Color Value In Use"),
				)

			if not row.custom_color_specification:
				frappe.throw(
					_("Color attribute value {0} must be mapped to a Color Specification.").format(
						frappe.bold(row.attribute_value)
					),
					title=_("Missing Color Specification Mapping"),
				)

			if not frappe.db.exists("Color Specification", row.custom_color_specification):
				frappe.throw(
					_("Color Specification {0} linked to attribute value {1} does not exist.").format(
						frappe.bold(row.custom_color_specification), frappe.bold(row.attribute_value)
					),
					title=_("Invalid Color Specification Mapping"),
				)

			if mapping_changed and not frappe.db.get_value(
				"Color Specification", row.custom_color_specification, "active"
			):
				frappe.throw(
					_("Color Specification {0} linked to attribute value {1} is inactive.").format(
						frappe.bold(row.custom_color_specification), frappe.bold(row.attribute_value)
					),
					title=_("Inactive Color Specification Mapping"),
				)

	def on_update(self):
		update_variant_attribute_values(self)
		update_variant_item_codes_for_abbr_renames(self)
		self.validate_exising_items()
		self.set_enabled_disabled_in_items()

	def set_enabled_disabled_in_items(self):
		db_value = self.get_doc_before_save()
		if not db_value or db_value.disabled != self.disabled:
			item_variant_table = frappe.qb.DocType("Item Variant Attribute")
			query = (
				frappe.qb.update(item_variant_table)
				.set(item_variant_table.disabled, self.disabled)
				.where(item_variant_table.attribute == self.name)
			)

			query.run()

	def get_variants_using_attribute(self, limit=None):
		iva = frappe.qb.DocType("Item Variant Attribute")
		i = frappe.qb.DocType("Item")
		query = (
			frappe.qb.from_(iva)
			.inner_join(i)
			.on(iva.parent == i.name)
			.select(i.name, iva.attribute_value.as_("value"))
			.where((iva.attribute == self.name) & i.variant_of.isnotnull() & (i.variant_of != ""))
		)

		return query.limit(limit).run(as_dict=1) if limit else query.run(as_dict=1)

	def validate_exising_items(self):
		"""Validate that if there are existing items with attributes, they are valid"""
		attributes_list = [d.attribute_value for d in self.item_attribute_values]
		removed_values = self.get_removed_attribute_values(attributes_list)

		for item in self.get_variants_using_attribute():
			if self.numeric_values:
				validate_is_incremental(self, self.name, item.value, item.name)
			elif item.value in removed_values:
				validate_item_attribute_value(
					attributes_list, self.name, item.value, item.name, from_variant=False
				)

	def get_removed_attribute_values(self, attributes_list):
		previous = self.get_doc_before_save()
		if not previous:
			return set()

		return {d.attribute_value for d in previous.item_attribute_values} - set(attributes_list)

	def validate_numeric_change(self):
		if self.is_new() or not self.has_value_changed("numeric_values"):
			return

		if self.get_variants_using_attribute(limit=1):
			frappe.throw(
				_("Numeric Values cannot be changed for Attribute {0} as it is used in variants").format(
					frappe.bold(self.name)
				)
			)

	def validate_numeric(self):
		if self.numeric_values:
			self.set("item_attribute_values", [])
			if self.from_range is None or self.to_range is None:
				frappe.throw(_("Please specify from/to range"))

			elif flt(self.from_range) >= flt(self.to_range):
				frappe.throw(_("From Range has to be less than To Range"))

			if flt(self.increment) <= 0:
				frappe.throw(_("Increment must be greater than 0"), ItemAttributeIncrementError)
		else:
			self.from_range = self.to_range = self.increment = 0

	def validate_duplication(self):
		values, abbrs = [], []
		for d in self.item_attribute_values:
			if d.attribute_value.lower() in map(str.lower, values):
				frappe.throw(
					_("Attribute value: {0} must appear only once").format(d.attribute_value.title())
				)
			values.append(d.attribute_value)

			if d.abbr.lower() in map(str.lower, abbrs):
				frappe.throw(_("Abbreviation: {0} must appear only once").format(d.abbr.title()))
			abbrs.append(d.abbr)
