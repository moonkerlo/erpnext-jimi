frappe.query_reports["Marker Set Buildability"] = {
	filters: [
		{
			fieldname: "company",
			fieldtype: "Link",
			options: "Company",
			reqd: 1,
			default: frappe.defaults.get_default("company"),
		},
		{
			fieldname: "set_item",
			fieldtype: "Link",
			options: "Item",
			label: __("Set Item"),
		},
		{
			fieldname: "warehouse",
			fieldtype: "Link",
			options: "Warehouse",
			label: __("Source Warehouse (blank = all company warehouses)"),
		},
		{
			fieldname: "target_sets",
			fieldtype: "Int",
			label: __("Target Sets (optional shortage view)"),
		},
	],
};
