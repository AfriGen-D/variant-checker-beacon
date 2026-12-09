# v1.1.19 deploy stopped at the sidecar: disk full

<!-- markdownlint-disable MD013 -- table rows and image lines run long -->

Status: OPEN. Measured against `71e1331` (tag v1.1.19) on 2026-12-07.

## Timeline (UTC)

| Time | Event | Source |
| --- | --- | --- |
| 07:25 | `deploy.yml` run 47771632123 dispatched | run metadata |
| 07:29:38 | `docker login` on the sidecar fails: `no space left on device` | job log |
| 07:29:39 | `docker pull` of the API image returns `denied` | job log |
| 07:29:41 | `deploy-sidecar` fails; `deploy` and `verify` skipped | run jobs |
| 07:31 | `/` on the sidecar: 19G used of 19G, 0 available, inodes 23% | `df` |
| 07:34 | `api-beacon.afrigen-d.dev` 503; production healthy on v1.1.18 | `curl` |

## Cause

VERIFIED: the sidecar's root disk is full. The login could not save its
credentials, so the pull that followed was not authenticated and was refused.

## What holds the space

- Docker images 7.2G (31 images, 2.4G reclaimable), build cache 2.3G (1.9G reclaimable)
- `beacon-dev-mongodb` JSON log 1.7G; the container has no log rotation options
- systemd journal 1.6G
- Twenty `beacon-api` image tags are kept on the host

## Also seen

All seven running containers were unhealthy or still starting. The sidecar API
(v1.1.18) did not answer `/api/health` within 5 seconds.

## Not established

- Which writer filled the disk.

## Update 07:35 to 07:38 UTC

VERIFIED: `beacon-dev-mongodb` exited on 3 December 15:28 with `no space left on
device`, so the disk was full by then. The public Beacon Network returned 500 on
`/api/health`.

Pruning the Docker build cache freed 1.9G; the Beacon Network answered 200 with no
restart. Starting `beacon-dev-mongodb` brought the sidecar API back (200). No logs,
images or volumes were deleted. The disk is still 90% full.

## Next

v1.1.19 was redeployed by the release conductor (run 47773396410, 07:43 UTC).

1. Remove old logs for more room (needs the owner's approval).
2. Follow-up: add log rotation and prune old images during the sidecar deploy.

Keep the `ghcr.io/mamanambiya/...` images: they may not exist in any registry.
