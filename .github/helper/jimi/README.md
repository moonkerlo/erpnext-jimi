# JIMI release-lock check

Commit [the workflow](../../workflows/jimi-release-lock.yml), this helper directory and
[the release lock](../../../doc/release-lock.json) together. No site credentials or
repository secrets are required. The check runs on pushes and pull requests to
`version-16`. For a manual run, select **Actions → JIMI release lock → Run workflow**
after the workflow is on the default branch. To block merges, require **Locked build
and R1A Block 1** in the branch rules. Review changes to the workflow, helpers and
approved pins together.

The check verifies the event SHA (the proposed merge on a pull request) against the
fork baseline. It checks out the exact Frappe commit. It uses one hosted runner, one
build and a fresh site with a private MariaDB socket and two loopback Redis processes.
The scripts call Frappe's Bench entry point from the candidate environment. Do not
run the site script in a development or production Bench.

The `jimi-lock-<sha>-<attempt>` artifact retains up to three records for 14 days:

- `build.json`: base, candidate, framework, versions and the SHA-256 fingerprint of
  those inputs, the installed Python package versions and generated asset bytes.
  The runner compares the fingerprint before migration, before tests and after tests.
- `installed.json`: the verified app list for the disposable site.
- `block1.json`: module names, exit codes, test counts, errors, failures and skips.
  Each module runs separately with `run-tests --lightmode --module`. A skip, missing
  summary, reduced test count or failed command fails the check. Inspect the job log
  for the failing test. An early failure can leave later records absent.

This is a source-build regression check, not an image digest, deployment approval,
web/worker/scheduler parity check or single-company C02 acceptance. It uses only the
seven R1A Block 1 modules, including legacy fixtures. It does not run Block 2.

Run the offline gate tests from the fork root with Python 3.11 or later:

```sh
python3 .github/helper/jimi/test_release_lock.py -v
```
