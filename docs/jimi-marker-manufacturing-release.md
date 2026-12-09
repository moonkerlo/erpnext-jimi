# Jimi Marker Manufacturing — MVP Release Notes & Checklist (Step 07)

**Plan revision:** 3.0 | **Status:** code-complete for Steps 00–06; test execution pending (agreed: "test later")

## Baseline

- Repository: `erpnext-jimi` fork, branch `version-16`
- Upstream base: ERPNext/Frappe **16.62.0** (`76df2a3`)
- Release candidate HEAD: **`1e86595`** (local commits below are on top of the base)
- Python/Docs: standard Frappe test infrastructure; no additional runtime deps

Local commit chain (oldest → newest):

```
abc5225 feat(stock): Color Specification and Allowed Color doctypes
459a5bc feat(stock): enforce the color model on Item, clean up legacy custom fields
c5d0517 subtree: merge erpnext-config repo into config/
9ad1dce ci: drop semantic-release workflow in fork
32b0e75 feat(stock): resolve item colors through Color attribute value mapping
b5327fb feat(stock): Item manufacturing role + marker set size fields (MM-001)
411da5d feat(stock): greenfield color identity rules
928c026 feat(manufacturing): isolate marker item rules; variant-path role inheritance
84f53c9 fix(stock): reject numeric configuration of the Color attribute (step 00 C03)
6e6d6c7 feat(manufacturing): step 02 inventory fixtures + S01–S07 tests
7be07fb feat(manufacturing): step 03 managed BOM rules + B01–B10 tests
ff8e766 feat(manufacturing): step 04 managed work-order contract + M01–M07 tests
bda8768 feat(manufacturing): step 05 set assembly guards + P01–P12 tests
1e86595 feat(reports): step 06 inventory reporting + R01–R09 tests
```

## Delivered scope (two-level architecture, no custom stock engine)

1. **Color foundation** — Color Specification / Allowed Color doctypes; attribute-value→color mapping; frozen mappings once used by a variant; numeric Color rejected; Item Group color requirements.
2. **Item master** — Manufacturing Role (Component / Marker / Marker Set / Packaging) + set size on Item; role inheritance through template→variant creation paths; set validation on creation.
3. **Inventory** — example warehouse layout, fixture catalog (24 colors, components, sets), standard receipts/transfers/scrap/negative-stock behaviour.
4. **BOM rules** — marker BOMs consume Component-role stock items only; set BOMs enforce whole-unit marker counts equal to the item's set size, no substitutes, composition frozen across revisions (packaging/process may change).
5. **Individual marker production** — standard Work Order → transfer-to-WIP → Manufacture flow; managed contract: same-concrete-item submitted BOM, unconditional.
6. **Set assembly** — multi-level BOMs disabled for set Work Orders (server-enforced), immediate inputs only; server-side Stock Entry guard reconciling actual consumption against the BOM composition per entry's good output; unlinked/Repack/alternate consumption paths rejected for managed sets.
7. **Reports (P1, shipped but optional for release)** — Component/Marker Stock by Color, Marker Set Buildability, Production Shortage.

## Test runbook (execute on a throwaway test site)

```bash
# from the bench root, on the test site
bench --site <test-site> migrate
bench --site <test-site> run-tests --module erpnext.stock.doctype.color_specification.test_color_specification
bench --site <test-site> run-tests --module erpnext.stock.doctype.item_attribute.test_item_attribute_color_mapping
bench --site <test-site> run-tests --module erpnext.stock.doctype.item.test_item_color_specification
bench --site <test-site> run-tests --module erpnext.manufacturing.marker_manufacturing.test_item_rules
bench --site <test-site> run-tests --module erpnext.manufacturing.marker_manufacturing.test_inventory_setup
bench --site <test-site> run-tests --module erpnext.manufacturing.marker_manufacturing.test_bom_rules
bench --site <test-site> run-tests --module erpnext.manufacturing.marker_manufacturing.test_marker_production
bench --site <test-site> run-tests --module erpnext.manufacturing.marker_manufacturing.test_set_production
bench --site <test-site> run-tests --module erpnext.manufacturing.marker_manufacturing.test_reports
```

All marker-manufacturing fixtures (`test_fixtures.py`) are idempotent and create their own companies/warehouses/colors; tests use delta-based assertions and unique throwaway records, so repeated runs on one site are safe. Standard ERPNext suites (item, BOM, work order, stock entry) should be run as regression around the touched controllers.

## Known limitations / not verified here

- **Tests have not been executed in this environment** (no bench/test site available here). They are written against the checked-out 16.62.0 controllers; first run may surface fixture/valuation adjustments. Do not label skipped tests as passed.
- The live Docker stack stays on images 16.52.0 and is untouched; migrating it to 16.62 is a separate, deliberate decision.
- Set valuation tests assume the fixed illustrative rates in the test modules; they are test assumptions, not factory recipes.
- Reservation semantics use the standard v16 work-order reservation helper; Stock Reservation Entry overlaps were verified against the checkout, not against live reserved stock (no live data yet).

## Rollback

- Code: `git revert` the local commits or reset the branch to the upstream base `76df2a3`.
- Database: the new doctypes/fields (Color Specification, Allowed Color, Item role/set-size fields, color custom fields) require `bench migrate` after a code revert. **Do not blindly downgrade schema on a site with new transactions** — restore a tested backup pair (code + database) if rollback is needed after go-live data entry.

## Deferred (explicit, tracked)

- **Step 08 (P2, not started):** production-planning configuration with stocked marker subassemblies; ink/marker/set lot traceability decision; QC/quarantine workflows; extended scrap/loss policies; barcode/Job Card configuration; automated cross-SKU allocation; visual BOM editors; separate app extraction. Each needs its own approved scope + regression evidence before implementation.
- **Open factory decisions (block real stock entry, not the MVP):** confirmed marker families/recipes, ink units & consumption, allowed packing losses/scrap procedure, warehouse naming in production, lot traceability at launch.
- Release gate: mark Steps 00–06 acceptance in the master plan once the runbook above passes on the test site.
