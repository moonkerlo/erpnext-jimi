# Jimi color model (divergent `version-16`)

This fork of `frappe/erpnext` is based on the upstream **stable `version-16`** branch and adds the
colour model used by the Jimi marker-barrel instance. It was originally built on a live site as
Custom DocTypes, Custom Fields, a Server Script and a Client Script; those definitions are now
part of the ERPNext source so they are versioned, reviewable and reproducible.

## What changed

| Path | Change |
|---|---|
| `erpnext/stock/doctype/color_specification/` | New standard DocType **Color Specification** (code, name, Pantone, Lab\*, family, type, ink formula, active flag, customer equivalents). Named by `color_code`. |
| `erpnext/stock/doctype/allowed_color/` | New child DocType **Allowed Color** (`color_specification` link + fetched `color_name`). |
| `erpnext/stock/doctype/item/item.json` | Item gets a *Color Specification* section: `sb_color_spec`, `custom_color_specification` (Link), `custom_color_code` (fetched, read only), `cb_color_spec`, `custom_color_family` (fetched, read only). |
| `erpnext/stock/doctype/item/item.py` | `validate_color_specification()` enforces the rules on every save (see below). |
| `erpnext/stock/doctype/item/item.js` | The Color Specification picker is filtered to the colors allowed on the Item Group and to active colors. |
| `erpnext/setup/doctype/item_group/item_group.json` | Item Group gets a *Color Specifications* section: `custom_color_required` and the `custom_allowed_colors` child table. |
| `erpnext/patches/v16_62/remove_legacy_color_custom_fields.py` | On an existing site, removes the Custom Field records that are now standard fields. `patches.txt` registers it as a post-model-sync patch. |

## Rules enforced by `Item.validate_color_specification()`

1. **Variants** – if an item has a `Color` variant attribute, it must point at an existing
   Color Specification, and `custom_color_specification` / `custom_color_code` /
   `custom_color_family` are kept in sync with it.
2. **Templates** – items with `has_variants` are exempt from the color requirement.
3. **Required color** – a stock item in an Item Group with `Color Required` set must have a
   Color Specification.
4. **Allowed colors** – if the Item Group lists Allowed Colors, the item's color must be one of them.
5. **Inactive colors** – a newly created item cannot pick an inactive Color Specification.

## Why the fieldnames still start with `custom_`

The live instance created these fields as Custom Fields, so the database columns are named
`custom_color_specification`, `custom_color_code`, `custom_color_family`, etc. Keeping the same
names means the patch above is a metadata cleanup only and **no data migration or column rename is
needed**. Renaming them later is possible, but would require a data-copy patch.

## Applying this fork

New site (built from this fork):

```bash
bench --site <site> migrate
```

Existing site that came from the stock ERPNext image:

```bash
# 1. switch the image/app to this fork, then
bench --site <site> migrate        # the v16_62 patch drops the duplicate Custom Field docs

# 2. remove the now-duplicated customization records, so validation is not applied twice
#    Desk -> Server Script "Item Color Specification Enforcement"  -> delete
#    Desk -> Client Script "Item Color Specification Picker Filter" -> delete
```

The colour *data* is site data and is deliberately not in this repo: it is seeded and backed up by
the `erpnext-config` repository (`setup/seed_color_model.py`, `setup/verify_color_model.py`,
`state/*.json`).

## Diverging from upstream

`version-16` here is **not** meant to receive upstream fixes by merge. To pick up upstream changes,
take a fresh `frappe/erpnext` `version-16` and re-apply this patch set (the files listed above), or
run `git rebase`/`git cherry-pick` on the fork's commits that touch them.
