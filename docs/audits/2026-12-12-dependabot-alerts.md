# Dependabot alerts on main, triaged

<!-- markdownlint-disable MD013 -- table rows and prose run long -->

Status: OPEN. Read 2026-12-12 10:20 SAST from the GitHub API (`dependabot/alerts?state=open`) against `0ad0ed3`.
Counts are alerts, not packages (one package can carry several).

## What the API returned

| Manifest | Alerts | Packages |
| --- | --- | --- |
| `requirements.txt` (API, runtime) | 18 | djangorestframework (5: 3 high, 2 medium), pymongo (4), Django (2: 1 high), dnspython (2 high), python-dotenv, simplejwt (low) |
| `afrigend-beacon2-tools/requirements.txt` (offline data tools) | 15 | pymongo (6), requests (3), black (2), pytest, tqdm, biopython (no fix) |
| `frontend/package-lock.json` | 4 | zod (high, runtime), cross-spawn (high, dev), glob and minimatch (dev) |

The `.scope` field says `runtime` for every pip row because pip has no dev/runtime split in a flat requirements file; `black` and `pytest` are
in the tools file and are not served to users.

## Why they are not one bump

NOT ESTABLISHED: that bumping fixes anything without breaking the API. Known constraints from CLAUDE.md "Known Issues": `django-mongoengine==0.5.4`
needs `Django<4.1` and the image is Python 3.9, while the patched Django and DRF releases listed above are 5.2.x and 3.17/3.18. A bump therefore
needs the django-mongoengine replacement or fork decision first, then a full backend test run. Dependabot PR #1 (pip, 2026-02-23) and #57 (frontend, 2026-08-20) are stale and
predate that decision.

## What is actionable without that decision

1. `frontend`: `zod` (high, runtime) and the dev-only `cross-spawn`, `glob`, `minimatch`. Next: `npm audit fix` in a worktree, `npm ci`, `tsc --noEmit`, `npm run lint`, `npm run build`.
2. `afrigend-beacon2-tools`: `requests`, `pymongo`, `tqdm`, `pytest`, `black` bumps, then `pytest tests/ -m "not requires_cyvcf2"` at the 80% gate. Offline only.
3. API pip bumps: parked behind the Django/django-mongoengine decision; record the decision in TASKS.md before any PR.

## Not done

No dependency was changed by this document.
