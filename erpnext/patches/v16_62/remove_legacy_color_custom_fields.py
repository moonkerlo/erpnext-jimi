# Copyright (c) 2026, Jimi and Contributors
# License: GNU General Public License v3. See license.txt

import frappe

# These started life as Custom Fields on a live site and are now standard fields
# declared in item.json / item_group.json. The database columns are the same, so
# only the Custom Field documents need to go: leaving them behind would list every
# field twice in the metadata.
LEGACY_FIELDS = {
	"Item": [
		"sb_color_spec",
		"custom_color_specification",
		"custom_color_code",
		"cb_color_spec",
		"custom_color_family",
	],
	"Item Group": [
		"sb_color_mgmt",
		"custom_color_required",
		"custom_allowed_colors",
	],
}


def execute():
	removed = []
	for doctype, fieldnames in LEGACY_FIELDS.items():
		for fieldname in fieldnames:
			name = frappe.db.get_value(
				"Custom Field", {"dt": doctype, "fieldname": fieldname}, "name"
			)
			if name:
				frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
				removed.append(name)

	if removed:
		frappe.clear_cache()
		print(f"Removed {len(removed)} legacy Color model Custom Field(s)")
