# ERPNext Color Modeling Setup & Operations

This directory contains the automation, scripts, and verified fixtures for marker manufacturer color modeling in ERPNext (v16.52.0 on `swarmer` port 8090).

## Architecture Highlights
- **Source of Truth**: Custom DocType `Color Specification` (document name / ID = `color_code`, `allow_rename = 0`).
- **Item Integration**: Link field `custom_color_specification` on `Item` with auto-fetched read-only code and family.
- **Enforcement Mechanism**: Server Script on `Item` at event `Before Validate`:
  - Mandatory color validation for non-template stock items when `Item Group.custom_color_required == 1`.
  - Allowed color list filtering when `Item Group.custom_allowed_colors` is populated.
  - Automatic synchronization from Variant Attribute `Color` directly to `custom_color_specification`.
  - Active-only check on new item creation (historical items with retired colors remain valid).
- **Variant Naming**: Item Attribute `Color` maintains values with abbreviation equal to the full color code (e.g. `BLU-014`), producing variant codes such as `CMP-BRL-001-BLU-014`.
- **Non-Destructive**: Retiring a color marks `active = 0` in `Color Specification` but never deletes the attribute value, safeguarding historical BOMs and transactions.

## Files
- `seed_color_model.py`: Idempotent script that configures DocTypes, Custom Fields, Item Attribute `Color`, Server Script, Client Script, and sample master data.
- `verify_color_model.py`: Complete 8-part automated acceptance test suite.

## Running / Re-applying

To re-apply or reconcile configuration into the Docker container:
```bash
docker cp /home/monksorlo/Jimi/ErpNext/setup/seed_color_model.py erpnext-backend-1:/home/frappe/frappe-bench/sites/frontend/seed_color_model.py
docker exec -i erpnext-backend-1 bench --site frontend console << 'EOF'
import sys
sys.path.append("/home/frappe/frappe-bench/sites/frontend")
import seed_color_model
seed_color_model.main()
EOF
```

To run the automated acceptance test matrix:
```bash
docker cp /home/monksorlo/Jimi/ErpNext/setup/verify_color_model.py erpnext-backend-1:/home/frappe/frappe-bench/sites/frontend/verify_color_model.py
docker exec -i erpnext-backend-1 bench --site frontend console << 'EOF'
import sys
sys.path.append("/home/frappe/frappe-bench/sites/frontend")
import verify_color_model
verify_color_model.run_all_tests()
EOF
```
