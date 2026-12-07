# Renovate `baseBranches` source of truth

Renovate only runs on branches listed in each preset's `baseBranches` array. Those lists are maintained in **`renovate/base-branches.json5`** and applied into the preset files with:

```bash
python3 script/apply-base-branches.py
```

CI runs `apply-base-branches.py --check` on changes under `renovate/` (see `.github/workflows/test-base-branches-renovate.yml`).

## Policy (per preset)

| Preset | `baseBranches` policy |
|--------|------------------------|
| `custom-renovate.json5` | All active GA release branches (RBC `additional-images-patch.yaml` digests) |
| `default-renovate.json5` | `main` + GA branches **after** main→release sync has stopped |
| `pipelines-renovate.json5` | `main` + active GA + **manual** EA branches |
| `ogx-renovate.json5` | Same GA set as custom, plus `main` |

## Safety gate (code freeze / sync)

Do **not** add a GA branch to `default-renovate.json5` while main→release sync is still enabled for that branch (branch still listed in `rhods-devops-infra` `src/config/releases.yaml`). Renovate Dockerfile and lockfile bumps race sync and cause merge conflicts.

Product Pages drives freeze dates; `schedule-stop-auto-merge.yaml` removes the branch from `releases.yaml`. **Only then** does automation open a draft PR here to extend `base-branches.json5`.

EA branches (`rhoai-*-ea.*`) stay under `pipelinesEaBranches` and are edited manually until Product Pages models EA streams.

## Automation

- **Enable after freeze:** `rhods-devops-infra` workflow `enable-renovate-base-branch.yaml` (chained from stop-auto-merge).
- **EOL removal:** not automated yet; open a PR to drop retired names from `base-branches.json5` and re-run apply.

## Manual override

If freeze was postponed but Product Pages was stale, re-add the branch to `releases.yaml` via rhods-devops-infra and close the draft Renovate enablement PR without merging.

Related Jira: [RHAI-19493](https://redhat.atlassian.net/browse/RHAI-19493).