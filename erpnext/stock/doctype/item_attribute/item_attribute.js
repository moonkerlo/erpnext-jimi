// Copyright (c) 2019, Frappe Technologies Pvt. Ltd. and contributors
// For license information, please see license.txt

frappe.ui.form.on("Item Attribute", {
	setup(frm) {
		// Only active Color Specifications may be mapped.
		frm.set_query("custom_color_specification", "item_attribute_values", () => ({
			filters: { active: 1 },
		}));
		toggle_color_specification_column(frm);
	},

	attribute_name(frm) {
		toggle_color_specification_column(frm);
	},

	numeric_values(frm) {
		// Numeric attributes have no discrete values; drop the rows so their
		// mandatory Attribute Value / Abbreviation don't block the save.
		if (frm.doc.numeric_values) {
			frm.clear_table("item_attribute_values");
			frm.refresh_field("item_attribute_values");
		}
	},
});

// The Color Specification mapping is only meaningful for the universal
// "Color" attribute; hide the column for every other attribute.
function toggle_color_specification_column(frm) {
	const grid = frm.fields_dict.item_attribute_values && frm.fields_dict.item_attribute_values.grid;
	if (!grid || !grid.update_docfield_property) return;

	const show = frm.doc.attribute_name === "Color";
	grid.update_docfield_property("custom_color_specification", "hidden", !show);
	frm.refresh_field("item_attribute_values");
}
