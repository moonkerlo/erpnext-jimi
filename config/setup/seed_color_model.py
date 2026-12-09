#!/usr/bin/env python3
"""
seed_color_model.py
Idempotent deployment of Color Modeling schema, fields, scripts, and initial masters in ERPNext.
Can be executed repeatedly via:
    bench --site frontend execute /home/frappe/frappe-bench/sites/frontend/seed_color_model.run
or piped through bench console.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

def setup_allowed_color_doctype():
    """Create child doctype Allowed Color if not existing."""
    dt_name = "Allowed Color"
    if not frappe.db.exists("DocType", dt_name):
        print(f"Creating DocType: {dt_name}")
        doc = frappe.get_doc({
            "doctype": "DocType",
            "name": dt_name,
            "module": "Stock",
            "custom": 1,
            "istable": 1,
            "is_submittable": 0,
            "editable_grid": 1,
            "track_changes": 1,
            "fields": [
                {
                    "fieldname": "color_specification",
                    "label": "Color Specification",
                    "fieldtype": "Link",
                    "options": "Color Specification",
                    "reqd": 1,
                    "in_list_view": 1
                },
                {
                    "fieldname": "color_name",
                    "label": "Color Name",
                    "fieldtype": "Data",
                    "read_only": 1,
                    "fetch_from": "color_specification.color_name",
                    "in_list_view": 1
                }
            ],
            "permissions": []
        })
        doc.insert(ignore_permissions=True)
    else:
        print(f"DocType {dt_name} already exists.")

def setup_color_specification_doctype():
    """Create master doctype Color Specification."""
    dt_name = "Color Specification"
    if not frappe.db.exists("DocType", dt_name):
        print(f"Creating DocType: {dt_name}")
        doc = frappe.get_doc({
            "doctype": "DocType",
            "name": dt_name,
            "module": "Stock",
            "custom": 1,
            "istable": 0,
            "is_submittable": 0,
            "allow_rename": 0,
            "autoname": "field:color_code",
            "search_fields": "color_name,pantone,short_code,color_family",
            "title_field": "color_name",
            "show_title_field_in_link": 1,
            "track_changes": 1,
            "fields": [
                {"fieldname": "color_code", "label": "Color Code", "fieldtype": "Data", "reqd": 1, "unique": 1, "in_list_view": 1, "in_standard_filter": 1},
                {"fieldname": "color_name", "label": "Color Name", "fieldtype": "Data", "reqd": 1, "in_list_view": 1, "in_global_search": 1},
                {"fieldname": "short_code", "label": "Short Code", "fieldtype": "Data", "in_list_view": 1},
                {"fieldname": "display_color", "label": "Display Color", "fieldtype": "Color", "in_list_view": 1},
                {"fieldname": "pantone", "label": "Pantone Equivalent", "fieldtype": "Data", "in_list_view": 1, "in_standard_filter": 1},
                {"fieldname": "cb_lab", "fieldtype": "Column Break"},
                {"fieldname": "lab_l", "label": "Lab L*", "fieldtype": "Float", "precision": "2"},
                {"fieldname": "lab_a", "label": "Lab a*", "fieldtype": "Float", "precision": "2"},
                {"fieldname": "lab_b", "label": "Lab b*", "fieldtype": "Float", "precision": "2"},
                {"fieldname": "sb_classification", "label": "Classification & Usage", "fieldtype": "Section Break"},
                {"fieldname": "color_family", "label": "Color Family", "fieldtype": "Select", "options": "Black\nBlue\nRed\nGreen\nYellow\nOrange\nPurple\nWhite\nMetallic\nOther", "in_standard_filter": 1},
                {"fieldname": "color_type", "label": "Color Type", "fieldtype": "Select", "options": "Material\nInk\nProduct", "default": "Material"},
                {"fieldname": "ink_formula", "label": "Ink Formula Code", "fieldtype": "Data"},
                {"fieldname": "cb_status", "fieldtype": "Column Break"},
                {"fieldname": "active", "label": "Active", "fieldtype": "Check", "default": "1", "in_standard_filter": 1},
                {"fieldname": "customer_specific", "label": "Customer Specific", "fieldtype": "Check", "default": "0"},
                {"fieldname": "customer_equivalent", "label": "Customer Equivalent", "fieldtype": "Small Text"},
                {"fieldname": "notes", "label": "Notes", "fieldtype": "Small Text"}
            ],
            "permissions": [
                {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1},
                {"role": "Stock Manager", "read": 1, "write": 1, "create": 1, "delete": 0},
                {"role": "Stock User", "read": 1, "write": 0, "create": 0, "delete": 0},
                {"role": "Manufacturing User", "read": 1, "write": 0, "create": 0, "delete": 0}
            ]
        })
        doc.insert(ignore_permissions=True)
    else:
        print(f"DocType {dt_name} already exists.")

def setup_custom_fields():
    """Create custom fields on Item Group and Item."""
    print("Setting up Custom Fields...")
    custom_fields = {
        "Item Group": [
            {
                "fieldname": "sb_color_mgmt",
                "label": "Color Specifications",
                "fieldtype": "Section Break",
                "insert_after": "item_group_defaults"
            },
            {
                "fieldname": "custom_color_required",
                "label": "Color Required",
                "fieldtype": "Check",
                "default": "0",
                "description": "Enforce mandatory Color Specification for non-template stock items in this group",
                "insert_after": "sb_color_mgmt"
            },
            {
                "fieldname": "custom_allowed_colors",
                "label": "Allowed Colors",
                "fieldtype": "Table",
                "options": "Allowed Color",
                "description": "Restrict items to these colors. Leave empty to allow any active color.",
                "insert_after": "custom_color_required"
            }
        ],
        "Item": [
            {
                "fieldname": "sb_color_spec",
                "label": "Color Specification",
                "fieldtype": "Section Break",
                "insert_after": "description"
            },
            {
                "fieldname": "custom_color_specification",
                "label": "Color Specification",
                "fieldtype": "Link",
                "options": "Color Specification",
                "insert_after": "sb_color_spec"
            },
            {
                "fieldname": "custom_color_code",
                "label": "Color Code",
                "fieldtype": "Data",
                "read_only": 1,
                "fetch_from": "custom_color_specification.color_code",
                "insert_after": "custom_color_specification"
            },
            {
                "fieldname": "cb_color_spec",
                "fieldtype": "Column Break",
                "insert_after": "custom_color_code"
            },
            {
                "fieldname": "custom_color_family",
                "label": "Color Family",
                "fieldtype": "Data",
                "read_only": 1,
                "fetch_from": "custom_color_specification.color_family",
                "insert_after": "cb_color_spec"
            }
        ]
    }
    create_custom_fields(custom_fields, update=True)
    print("Custom fields created / reconciled.")

def setup_server_script():
    """Create or update Item Before Validate Server Script."""
    script_name = "Item Color Specification Enforcement"
    script_code = '''# Server Script: Item Before Validate
# Enforces Color Specification rules, Allowed Colors, Active check, and Variant synchronization.

# 1. Variant Attribute Synchronization
# When an item is a variant (or has attributes table with Color), sync Color attribute -> custom_color_specification
if doc.attributes:
    color_attr_val = None
    for attr in doc.attributes:
        if attr.attribute == "Color":
            color_attr_val = attr.attribute_value
            break
    
    if color_attr_val:
        # Verify color specification exists
        color_spec = frappe.db.get_value(
            "Color Specification",
            color_attr_val,
            ["name", "active", "color_code", "color_family"],
            as_dict=True
        )
        if not color_spec:
            frappe.throw(
                f"Color Specification '{color_attr_val}' does not exist for variant Color attribute.",
                title="Invalid Color Attribute"
            )
        
        # Keep custom_color_specification synchronized with variant attribute
        doc.custom_color_specification = color_spec.name
        doc.custom_color_code = color_spec.color_code
        doc.custom_color_family = color_spec.color_family

# 2. Template items do NOT require a color
# Non-template stock items require validation
if not doc.has_variants:
    # 3. Check Item Group requirements for stock items
    if doc.is_stock_item and doc.item_group:
        group_info = frappe.db.get_value(
            "Item Group",
            doc.item_group,
            ["custom_color_required"],
            as_dict=True
        )
        
        if group_info and group_info.custom_color_required:
            if not doc.custom_color_specification:
                frappe.throw(
                    f"Color Specification is mandatory for stock items in Item Group '{doc.item_group}'.",
                    title="Color Specification Required"
                )
            
            # Check Allowed Colors on Item Group
            allowed_rows = frappe.get_all(
                "Allowed Color",
                filters={"parent": doc.item_group, "parenttype": "Item Group"},
                fields=["color_specification"]
            )
            
            if allowed_rows:
                allowed_codes = [r.color_specification for r in allowed_rows]
                if doc.custom_color_specification not in allowed_codes:
                    frappe.throw(
                        f"Color Specification '{doc.custom_color_specification}' is not permitted for Item Group '{doc.item_group}'. Allowed colors: {', '.join(allowed_codes)}",
                        title="Disallowed Color Specification"
                    )

    # 4. Check Active status on new items or when selecting color
    if doc.custom_color_specification:
        spec_active = frappe.db.get_value("Color Specification", doc.custom_color_specification, "active")
        if doc.is_new() and spec_active == 0:
            frappe.throw(
                f"Color Specification '{doc.custom_color_specification}' is inactive and cannot be selected for new items.",
                title="Inactive Color Specification"
            )
'''

    if frappe.db.exists("Server Script", script_name):
        doc = frappe.get_doc("Server Script", script_name)
        doc.script_type = "DocType Event"
        doc.reference_doctype = "Item"
        doc.doctype_event = "Before Validate"
        doc.script = script_code
        doc.disabled = 0
        doc.save(ignore_permissions=True)
        print(f"Updated Server Script: {script_name}")
    else:
        doc = frappe.get_doc({
            "doctype": "Server Script",
            "name": script_name,
            "script_type": "DocType Event",
            "reference_doctype": "Item",
            "doctype_event": "Before Validate",
            "script": script_code,
            "disabled": 0
        })
        doc.insert(ignore_permissions=True)
        print(f"Created Server Script: {script_name}")

def setup_client_script():
    """Create or update Item Client Script for UX filtering."""
    script_name = "Item Color Specification Picker Filter"
    client_code = '''frappe.ui.form.on('Item', {
    refresh: function(frm) {
        frm.trigger('update_color_query');
    },
    item_group: function(frm) {
        frm.trigger('update_color_query');
    },
    update_color_query: function(frm) {
        if (!frm.doc.item_group) {
            frm.set_query('custom_color_specification', function() {
                return { filters: { active: 1 } };
            });
            return;
        }

        frappe.call({
            method: 'frappe.client.get',
            args: {
                doctype: 'Item Group',
                name: frm.doc.item_group
            },
            callback: function(r) {
                if (r.message && r.message.custom_allowed_colors && r.message.custom_allowed_colors.length > 0) {
                    var allowed = r.message.custom_allowed_colors.map(function(d) {
                        return d.color_specification;
                    });
                    frm.custom_allowed_color_cache = allowed;
                    frm.set_query('custom_color_specification', function() {
                        return {
                            filters: [
                                ['Color Specification', 'name', 'in', allowed],
                                ['Color Specification', 'active', '=', 1]
                            ]
                        };
                    });
                } else {
                    frm.custom_allowed_color_cache = null;
                    frm.set_query('custom_color_specification', function() {
                        return {
                            filters: [
                                ['Color Specification', 'active', '=', 1]
                            ]
                        };
                    });
                }
            }
        });
    }
});
'''
    if frappe.db.exists("Client Script", script_name):
        doc = frappe.get_doc("Client Script", script_name)
        doc.dt = "Item"
        doc.script = client_code
        doc.enabled = 1
        doc.save(ignore_permissions=True)
        print(f"Updated Client Script: {script_name}")
    else:
        doc = frappe.get_doc({
            "doctype": "Client Script",
            "name": script_name,
            "dt": "Item",
            "script": client_code,
            "enabled": 1
        })
        doc.insert(ignore_permissions=True)
        print(f"Created Client Script: {script_name}")

def sync_item_attribute_color():
    """Ensure Item Attribute Color exists and contains active color codes with equal abbreviation."""
    attr_name = "Color"
    if not frappe.db.exists("Item Attribute", attr_name):
        print(f"Creating Item Attribute: {attr_name}")
        attr_doc = frappe.get_doc({
            "doctype": "Item Attribute",
            "attribute_name": attr_name,
            "item_attribute_values": []
        })
        attr_doc.insert(ignore_permissions=True)
    else:
        attr_doc = frappe.get_doc("Item Attribute", attr_name)

    existing_values = {v.attribute_value: v for v in attr_doc.item_attribute_values}

    # Fetch all color specifications
    specs = frappe.get_all("Color Specification", fields=["name", "color_code", "active"])
    changed = False

    for s in specs:
        if not s.active:
            print(f"Skipping inactive Color Specification: {s.name}")
            continue
        code = s.color_code or s.name
        if code not in existing_values:
            print(f"Adding Item Attribute Value: {code} (abbr: {code})")
            attr_doc.append("item_attribute_values", {
                "attribute_value": code,
                "abbr": code,
                "custom_color_specification": s.name
            })
            changed = True
        else:
            # Ensure abbreviation is equal to code
            row = existing_values[code]
            if row.abbr != code:
                print(f"Correcting Item Attribute Value abbreviation for {code}: {row.abbr} -> {code}")
                row.abbr = code
                changed = True
            # Legacy rows may predate the mandatory mapping rule
            if not row.custom_color_specification:
                print(f"Mapping Item Attribute Value {code} to Color Specification {s.name}")
                row.custom_color_specification = s.name
                changed = True

    if changed:
        attr_doc.save(ignore_permissions=True)
        print("Item Attribute Color synchronized.")
    else:
        print("Item Attribute Color already up to date.")

def seed_sample_colors():
    """Seed sample marker colors from erpnext_color_modeling.md."""
    samples = [
        {
            "color_code": "BLK-001",
            "color_name": "Standard Black",
            "short_code": "BLK",
            "display_color": "#101010",
            "pantone": "Black C",
            "lab_l": 12.40,
            "lab_a": 0.30,
            "lab_b": -0.80,
            "color_family": "Black",
            "color_type": "Material",
            "active": 1
        },
        {
            "color_code": "BLU-014",
            "color_name": "Royal Blue",
            "short_code": "RBL",
            "display_color": "#174D78",
            "pantone": "5405 C",
            "lab_l": 31.17,
            "lab_a": -5.23,
            "lab_b": -18.62,
            "color_family": "Blue",
            "color_type": "Material",
            "active": 1
        },
        {
            "color_code": "RED-006",
            "color_name": "Signal Red",
            "short_code": "SRED",
            "display_color": "#D32F2F",
            "pantone": "186 C",
            "lab_l": 42.10,
            "lab_a": 55.40,
            "lab_b": 28.20,
            "color_family": "Red",
            "color_type": "Material",
            "active": 1
        },
        {
            "color_code": "GRN-003",
            "color_name": "Emerald Green",
            "short_code": "EGRN",
            "display_color": "#2E7D32",
            "pantone": "348 C",
            "lab_l": 38.50,
            "lab_a": -32.10,
            "lab_b": 15.60,
            "color_family": "Green",
            "color_type": "Material",
            "active": 1
        },
        {
            "color_code": "RET-099",
            "color_name": "Retired Vintage Yellow",
            "short_code": "VYEL",
            "display_color": "#FBC02D",
            "pantone": "116 C",
            "lab_l": 80.00,
            "lab_a": 5.00,
            "lab_b": 70.00,
            "color_family": "Yellow",
            "color_type": "Material",
            "active": 0  # Inactive test
        }
    ]

    for data in samples:
        code = data["color_code"]
        if not frappe.db.exists("Color Specification", code):
            print(f"Seeding Color Specification: {code} ({data['color_name']})")
            doc = frappe.get_doc({"doctype": "Color Specification", **data})
            doc.insert(ignore_permissions=True)
        else:
            doc = frappe.get_doc("Color Specification", code)
            for k, v in data.items():
                setattr(doc, k, v)
            doc.save(ignore_permissions=True)

def seed_sample_item_groups():
    """Seed marker component item groups with color settings."""
    # Marker Barrel requires color, restricted to BLK-001, BLU-014, RED-006
    groups = [
        {
            "name": "Marker Barrel",
            "parent_item_group": "All Item Groups",
            "custom_color_required": 1,
            "allowed_colors": ["BLK-001", "BLU-014", "RED-006"]
        },
        {
            "name": "Marker Cap",
            "parent_item_group": "All Item Groups",
            "custom_color_required": 1,
            "allowed_colors": []  # unrestricted active colors
        },
        {
            "name": "Solvent",
            "parent_item_group": "All Item Groups",
            "custom_color_required": 0,
            "allowed_colors": []
        }
    ]

    for g in groups:
        name = g["name"]
        if not frappe.db.exists("Item Group", name):
            print(f"Creating Item Group: {name}")
            doc = frappe.get_doc({
                "doctype": "Item Group",
                "item_group_name": name,
                "parent_item_group": g["parent_item_group"],
                "is_group": 0,
                "custom_color_required": g["custom_color_required"]
            })
            for c in g["allowed_colors"]:
                doc.append("custom_allowed_colors", {"color_specification": c})
            doc.insert(ignore_permissions=True)
        else:
            doc = frappe.get_doc("Item Group", name)
            doc.custom_color_required = g["custom_color_required"]
            doc.custom_allowed_colors = []
            for c in g["allowed_colors"]:
                doc.append("custom_allowed_colors", {"color_specification": c})
            doc.save(ignore_permissions=True)
            print(f"Updated Item Group: {name}")

def main():
    print("=== Starting Color Model Setup ===")
    setup_color_specification_doctype()
    setup_allowed_color_doctype()
    setup_custom_fields()
    setup_server_script()
    setup_client_script()
    seed_sample_colors()
    sync_item_attribute_color()
    seed_sample_item_groups()
    frappe.db.commit()
    print("=== Color Model Setup Completed Successfully ===")

if __name__ == "__main__":
    main()
