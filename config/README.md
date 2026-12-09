# ERPNext stack — swarmer (:8090)

Everything needed to rebuild or re-apply this ERPNext instance, versioned in git so any
change can be rolled back.

## What lives here

```text
erpnext/
├── compose.yaml          # live docker compose (frappe/erpnext v16.52.0, mariadb, redis)
├── docs/                 # color-modeling design doc (mirrored from ~/Jimi/ErpNext)
├── setup/                # seed + verify scripts (mirrored from ~/Jimi/ErpNext/setup)
├── scripts/
│   ├── export_state.py   # dumps live DB customizations to JSON
│   └── sync.sh           # export -> mirror -> commit -> push (cron, daily 03:30)
├── state/                # AUTO-GENERATED snapshot of the live site (do not hand-edit)
└── var/                  # sync.log + lock file (gitignored)
```

`state/` is the truth about what is actually configured in the database:

| File | Contents |
|---|---|
| `doctypes/*.json` | custom DocTypes (`Color Specification`, `Allowed Color`) with fields + permissions |
| `custom_fields.json` | every Custom Field (`Item`, `Item Group`, …) |
| `scripts/*.json` | Server Scripts and Client Scripts (full source) |
| `item_attributes/*.json` | Item Attribute `Color` and its values/abbreviations |
| `property_setters.json` | Property Setters, if any |
| `data/*.json` | master data snapshots: color specs, item groups + allowed colors |
| `site_meta.json` | versions, installed apps, non-secret site config |

## Automatic snapshot

`scripts/sync.sh` runs daily at 03:30 from cron (`30 3 * * *`):

```text
live DB --> export_state.py --> state/*.json
~/Jimi/ErpNext/setup --> setup/          (mirrored, do not edit here)
                                      --> git commit (only if something changed)
                                      --> git push origin main
```

A separate daily job at 03:15 runs `scripts/backup.sh` (DB + files, copied off-volume,
30-day retention). Both write to `var/cron.log`; `var/sync.log` holds sync detail.

Verified end-to-end on 2026-10-22: creating a Color Specification in the UI appeared in
`state/data/color_specifications.json`, was committed and pushed within one cycle; deleting
it produced a second commit and push.

Run manually:

```bash
/home/monksorlo/erpnext/scripts/sync.sh
```

## Rolling back

**1. Undo a customization change (scripts / fields / doctypes)**

```bash
cd /home/monksorlo/erpnext
git log --oneline -n 20          # find the good commit
git show <sha>:state/scripts/server_scripts.json   # inspect what it looked like
```

Then re-apply by editing the affected script/field in the Desk UI, or restore the whole
model from a checkout:

```bash
git checkout <sha> -- state/ setup/
# feed the JSON back in (see below)
```

**2. Restore the whole database (hard recovery)**

Backups live outside git (they are binary and large), in two places:

```text
container: /home/frappe/frappe-bench/sites/frontend/private/backups/
host:      /home/monksorlo/Jimi/ErpNext/backups/backups/
```

```bash
docker exec erpnext-backend-1 bench --site frontend restore \
  /home/frappe/frappe-bench/sites/frontend/private/backups/<file>-database.sql.gz \
  --with-public-files .../files.tar --with-private-files .../private-files.tar
docker exec erpnext-backend-1 bench --site frontend migrate
docker compose -f /home/monksorlo/erpnext/compose.yaml restart backend frontend queue-short queue-long scheduler websocket
```

**3. Rebuild the stack from zero**

```bash
docker compose -f /home/monksorlo/erpnext/compose.yaml up -d
# then re-apply the color model:
docker cp setup/seed_color_model.py erpnext-backend-1:/home/frappe/frappe-bench/sites/frontend/
docker exec -i erpnext-backend-1 bench --site frontend console < <(echo "import sys; sys.path.append('/home/frappe/frappe-bench/sites/frontend'); import seed_color_model; seed_color_model.main()")
```

## Remote

`origin` → private Gitea at `https://fantaworld.online:3308/monksorlo/erpnext-config`
(token is embedded in `.git/config`, same pattern as the other repos on this host).

## Notes

- `frappe_docker/` is the upstream checkout used to generate `compose.yaml` — ignored by git.
- `state/` is generated. Editing it by hand has no effect on the live site and is overwritten
  on the next sync; change the live site (UI or `seed_color_model.py`) instead.
- Secrets: `site_config.json` contains the DB password; it is **not** exported
  (`export_state.py` strips any key containing `password`/`secret`).
