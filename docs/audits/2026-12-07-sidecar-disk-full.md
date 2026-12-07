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

- When the disk filled. SUSPECTED around 3 December, the last write to the MongoDB log.
- Whether the containers recover on their own once space is freed.

## Next

1. Free space (deletes logs on the host, so it needs the owner's approval).
2. Re-check health, then redeploy v1.1.19.
3. Follow-up: add log rotation and prune old images during the sidecar deploy.

Keep the `ghcr.io/mamanambiya/...` images: they may not exist in any registry.
