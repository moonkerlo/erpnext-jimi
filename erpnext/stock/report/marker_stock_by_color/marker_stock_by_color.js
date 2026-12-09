frappe.query_reports["Individual Marker Stock by Color"] = {
	filters: [
		{
			fieldname: "company",
			fieldtype: "Link",
			options: "Company",
			reqd: 1,
			default: frappe.defaults.get_default("company"),
		},
		{
			fieldname: "warehouse",
			fieldtype: "Link",
			options: "Warehouse",
		},
		{
			fieldname: "color_code",
			fieldtype: "Data",
			label: __("Color Code"),
		},
		{
			fieldname: "item",
			fieldtype: "Link",
			options: "Item",
			label: __("Item"),
		},
	],
};
