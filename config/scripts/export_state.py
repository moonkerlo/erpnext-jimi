"""
export_state.py — dump the live ERPNext customization state to JSON files.

Runs inside the erpnext-backend-1 container under:
    bench --site frontend console

Writes to ERP_STATE_DIR (default /tmp/erpnext_export/out). Idempotent and read-only.
"""

import json
import os
import frappe

OUT = os.environ.get("ERP_STATE_DIR", "/tmp/erpnext_export/out")


def dump(name, payload):
    path = os.path.join(OUT, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True, default=str)
        f.write("\n")


def export_custom_doctypes():
    """Export every custom DocType (created in UI / by our seed script)."""
    names = frappe.get_all(
        "DocType",
        filters={"custom": 1},
        fields=["name", "module"],
        order_by="name",
    )
    index = {}
    for row in names:
        dt = frappe.get_doc("DocType", row.name)
        data = dt.as_dict()
        # Drop volatile/runtime keys that churn without semantic change
        for key in ("modified", "creation", "owner", "modified_by", "idx", "lft", "rgt"):
            data.pop(key, None)
        for f in data.get("fields", []) or []:
            for key in ("modified", "creation", "owner", "modified_by", "idx", "parent", "parentfield", "parenttype", "doctype"):
                f.pop(key, None)
        for p in data.get("permissions", []) or []:
            for key in ("modified", "creation", "owner", "modified_by", "idx", "parent", "parentfield", "parenttype", "doctype"):
                p.pop(key, None)
        safe = frappe.scrub(row.name)
        dump(f"doctypes/{safe}.json", data)
        index[row.name] = f"doctypes/{safe}.json"
    dump("doctypes/_index.json", index)


def export_custom_fields():
    rows = frappe.get_all(
        "Custom Field",
        fields=[
            "name", "dt", "fieldname", "label", "fieldtype", "options", "reqd",
            "read_only", "hidden", "default", "fetch_from", "insert_after",
            "description", "in_list_view", "in_standard_filter", "precision",
            "depends_on", "mandatory_depends_on", "read_only_depends_on",
        ],
        order_by="dt, idx",
    )
    dump("custom_fields.json", rows)


def export_scripts():
    server = frappe.get_all(
        "Server Script",
        fields=["name", "script_type", "reference_doctype", "doctype_event", "script", "disabled", "api_method"],
        order_by="name",
    )
    client = frappe.get_all(
        "Client Script",
        fields=["name", "dt", "view", "enabled", "script"],
        order_by="name",
    )
    dump("scripts/server_scripts.json", server)
    dump("scripts/client_scripts.json", client)


def export_item_attributes():
    rows = frappe.get_all("Item Attribute", fields=["name", "numeric_values", "from_range", "increment"], order_by="name")
    for row in rows:
        vals = frappe.get_all(
            "Item Attribute Value",
            filters={"parent": row["name"], "parenttype": "Item Attribute"},
            fields=["attribute_value", "abbr"],
            order_by="idx",
        )
        row["values"] = vals
        safe = frappe.scrub(row["name"])
        dump(f"item_attributes/{safe}.json", row)
    dump("item_attributes/_index.json", [r["name"] for r in rows])


def export_property_setters():
    rows = frappe.get_all(
        "Property Setter",
        fields=["name", "doc_type", "field_name", "property", "value", "property_type"],
        order_by="doc_type, field_name",
    )
    dump("property_setters.json", rows)


def export_master_data():
    """Small, human-reviewable snapshots of the masters our model depends on."""
    dump(
        "data/color_specifications.json",
        frappe.get_all("Color Specification", fields=["*"], order_by="name"),
    )
    groups = frappe.get_all(
        "Item Group",
        fields=["name", "item_group_name", "parent_item_group", "is_group", "custom_color_required"],
        order_by="name",
    )
    for g in groups:
        g["allowed_colors"] = frappe.get_all(
            "Allowed Color",
            filters={"parent": g["name"], "parenttype": "Item Group"},
            fields=["color_specification"],
            order_by="idx",
        )
    dump("data/item_groups.json", groups)


def export_site_meta():
    cfg = frappe.get_site_config() if hasattr(frappe, "get_site_config") else {}
    safe_cfg = {k: v for k, v in (cfg or {}).items() if "password" not in k.lower() and "secret" not in k.lower()}
    dump(
        "site_meta.json",
        {
            "site": frappe.local.site,
            "frappe_version": frappe.__version__,
            "erpnext_version": frappe.get_attr("erpnext.__version__") if frappe.db.exists("Module Def", "ERPNext") else None,
            "installed_apps": frappe.get_installed_apps(),
            "site_config": safe_cfg,
        },
    )


def main():
    os.makedirs(OUT, exist_ok=True)
    export_custom_doctypes()
    export_custom_fields()
    export_scripts()
    export_item_attributes()
    export_property_setters()
    export_master_data()
    export_site_meta()
    print("EXPORT_OK", OUT)


main()
