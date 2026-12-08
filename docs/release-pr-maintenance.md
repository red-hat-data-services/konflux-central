# Checked-in release PR PipelineRuns

On `rhoai-3.7` and `rhoai-3.7-ea.1`, both push and PR PipelineRuns live in KC's
`pipelineruns/<repository>/.tekton/`. Push files are authoritative for shared build
settings; PR files are derived artifacts reviewed and merged alongside them.
Component sync copies these files; it never generates or repairs them.
Older releases are outside this migration. Main's cross-release PR flow is unchanged.

## Regenerate before submitting a release PR

Use current KC **main** for orchestration and `tekton-templates/release-pr`, the
release checkout for inputs/output, and the shared `validate-tekton-dev` tooling:

```sh
uv run /path/to/kc-main/script/regenerate_release_prs.py \
  --path /path/to/kc-release-checkout \
  --tooling /path/to/devops-shared-resources \
  --branch rhoai-3.7 --fix
```

Add `--repository kserve` to limit generation to one component. Omit `--fix` for
a read-only consistency check: it prints a diff and exits nonzero if files are
missing or stale. Add `--report-dir /tmp/kc-release-pr-reports` to retain staging
and validation diagnostics, including on failure. Include regenerated files in the **same PR** as push changes.
There is no post-merge repair window and no component checkout is needed.
Generation does not commit, push, fetch, or publish anything.

The command reuses `prepare_release_sync.py` and shared `validate-tekton --fix`
in isolated staging directories. Every selected component must pass validation
and idempotence before any output is copied into the release checkout. Push and
other non-PR files must remain byte-for-byte unchanged. Existing checked-in PR
filenames and comment settings are preserved; new children use policy defaults.
Ambiguous matches, orphan PRs, unsupported settings, unsafe paths, duplicate YAML
keys, invalid/duplicate rendered names, and incomplete coverage fail closed.
Removing a push parent requires explicitly reviewing its orphaned PR child.

The `Check checked-in release PR pipelines` workflow checks release PR candidates
against main's policy. Its implementation lives only on main in
`.github/workflows/reusable-check-release-pr-pipelines.yml`. Release branches
contain thin `check-release-pr-pipelines.yml` stubs that call it at `@main`,
passing the release branch and PR head SHA (or dispatch SHA) explicitly. Policy
and orchestration default to main; release stubs do not opt into skipping an
unmigrated release. No secrets are inherited.

Main's small entry point calls the reusable workflow locally, so policy PRs on
main test both release snapshots against the proposed implementation and policy.
Only these main callers opt into skipping releases not yet migrated. Configure
the resulting check as required for the rollout releases after migration; verify
its final check-run name because the reusable job adds a level to the job name.
The workflow is read-only and uploads its diff/log; it does not patch contributor
branches. A policy change on main can require regeneration PRs in both releases;
preview those changes before merging the policy. The policy is deliberately not
pinned, so unrelated release PRs may fail until policy drift is reconciled.

## Copy-only component sync

`sync-pipelineruns.yml` copies checked-in push and PR files together. Before copying,
its **Check for unexpected component PR pipelines before sync** step runs the
read-only `check_release_sync.py` checks. These reject component PR filenames
missing from KC, filename collisions, and changes to explicitly preserved
component pipeline identities. This prevents duplicate triggers from an incomplete
migration. The check does not generate, delete, rename, or fix files. Preserved
pipelines use the exact branch-scoped identity rules in `ownership.yaml`.
Unrelated component resources remain untouched.

Sync's existing manual `dry_run` still skips publication, not its local sync
commit. Use it only after reviewing the KC diff. No new publication permissions
or automatic KC PR creation are introduced by this change.

## Rollout order

1. Land orchestration, guard, and policy/checking support on main before release
   sync references the new guard. Main-policy PR checks skip releases that have
   not yet adopted the new check workflow, allowing this staged bootstrap.
2. Backflow existing **managed** component PR PipelineRuns verbatim from each
   matching release branch. Preserve filenames (including legacy spelling),
   comments, and all other bytes. Review conflicts with existing KC PR files;
   keep separately owned component pipelines outside KC under the ownership
   policy. This is a one-time import, not ongoing bidirectional sync.
3. Record each component source SHA, imported file hash, and unavailable input in
   `docs/release-pr-backflow.json` on the release branch. Incomplete coverage is a
   rollout blocker, not permission to substitute fresh generation for unreadable
   component files. Existing audit reports are historical evidence only.
4. Run regeneration against the imported baseline in an isolated copy. Review
   push/template drift separately from the verbatim import; apply approved
   normalization as a distinct change. Generate missing children only after
   confirming that no live managed child exists. Review the resulting files
   **together with** the copy-only sync change and consistency-check workflow.
   Verify unchanged push files, full coverage, and a second regeneration with no
   diff. Run local regression tests and YAML/workflow checks.
5. Run sync dry-run for representative components on each release and inspect
   exact diffs before authorizing normal publication.
6. Enable the required consistency check on both release branches. Do not expand
   to older releases without a separate migration decision.

The one-time legacy tenant cleanup remains separate; see
[the historical audit](release-pr-sync-audit.md) and
[RHAI-19583](https://redhat.atlassian.net/browse/RHAI-19583).
