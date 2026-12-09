frappe.query_reports["Production Shortage"] = {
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
			reqd: 1,
			label: __("Set Item"),
		},
		{
			fieldname: "target_qty",
			fieldtype: "Int",
			reqd: 1,
			label: __("Target Sets"),
		},
		{
			fieldname: "warehouse",
			fieldtype: "Link",
			options: "Warehouse",
			label: __("Source Warehouse (blank = all company warehouses)"),
		},
	],
};
