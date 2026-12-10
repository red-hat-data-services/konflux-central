# Checked-in release PR PipelineRuns

On `rhoai-3.7` and `rhoai-3.7-ea.1`, push and PR PipelineRuns live in KC's
`pipelineruns/<repository>/.tekton/`. PR files are directly maintained, reviewed
configuration, not generated artifacts. Component sync copies checked-in files;
it does not generate or repair them. Older releases and main's cross-release PR
flow are outside this policy.

## Validate before submitting a release PR

Use current KC **main** for `tekton-templates/release-pr`, the release checkout
for the candidate files, and the shared `validate-tekton-dev` tooling:

```sh
uv run /path/to/devops-shared-resources/scripts/validate-tekton \
  --path /path/to/kc-release-checkout \
  --config-dir /path/to/kc-main/tekton-templates/release-pr \
  --branch rhoai-3.7 --no-checkout --json
```

Add `--pipeline-dir pipelineruns/kserve` to limit validation to one component.
The command validates the original checked-in documents without `--fix`,
generation, temporary reconstructed children, byte comparisons, or writes.
KC no longer provides a release PR generation command or generation policy.

`pull-request.yaml.j2` declares the required PR settings, including annotations,
PR source/revision placeholders, output image/tag, expiration, notifications,
pipeline revision, and Git authentication. Parent-dependent template expressions
still use the matching push PipelineRun, including for expected CEL filters.
Existing PRs without a matching parent fail validation.

Settings not constrained by the template are independently maintained: PR-only
timeouts, resource overrides, and build parameters do not fail merely because
they differ from a push file. YAML key/parameter ordering and comments are not
byte-compared, although template-controlled string values (including CEL text)
still must satisfy the validator. Changes to push files do not automatically
require regenerating PR files; review related PR settings when appropriate.

Validation checks existing PRs; it does **not** require every push PipelineRun
to have a PR child, nor create missing children. Other PipelineRun and FIPS jobs
remain separate checks. This workflow does not execute builds or simulate nudge
PRs.

## CI policy

The `Check checked-in release PR pipelines` workflow validates release PR
candidates using main's policy. Its implementation lives on main in
`.github/workflows/reusable-check-release-pr-pipelines.yml`. Thin release stubs
call it at `@main`, passing the release branch and candidate SHA explicitly.
The workflow invokes `validate-tekton` directly and uploads its JSON diagnostics.
It does not patch branches or inherit secrets.

Main's entry point checks both release snapshots against the proposed policy.
Only main callers can skip releases that have not adopted the release workflow
stub; release callers never opt into that bootstrap skip. Workflow/job identities
remain unchanged. A policy change on main can require edits to either release's
PR files; validate both inventories before merging policy changes.

## Copy-only component sync

`sync-pipelineruns.yml` copies checked-in push and PR files together. Before copying,
`script/check_release_sync.py` rejects downstream PR filenames that collide with
KC non-PR files, unsafe filesystem entries, duplicate YAML keys, and
multi-document PipelineRuns. It does not compare the complete contents of
managed component files: KC remains their source of truth. The main workflow
calls this step **Check component PR filename collisions before sync**; existing
release workflows may retain the older step label while running main's guard.

Downstream-only PR pipelines are deliberately allowed without an ownership
mapping, approved filename list, or build-identity check. KC sync leaves them
alone even if their application/component labels, build context, or image change.
Such pipelines may trigger additional builds; validating KC's inventory does not
validate or deduplicate them. Presence in a component repo or historical KC bot
sync does not adopt a file into KC management.

The guard never generates, adopts, deletes, renames, or repairs pipeline files.
It does not interpret a managed-by annotation as deletion authority. Any future
annotation-based pruning is a separate, explicitly enabled sync feature; merely
allowing a downstream-only file does not authorize its deletion. Unrelated
component resources remain untouched.

Sync's existing manual `dry_run` skips publication, not its local sync commit.
No new dispatch, publication, or PR creation permissions are introduced.

## Migration provenance

The one-time component backflow is recorded in each release's
`docs/release-pr-backflow.json`, including original source SHAs/hashes and explicit
refreshes or normalizations. It is historical provenance, not ongoing
bidirectional synchronization or a validation-time byte-equality requirement.

The one-time legacy tenant cleanup remains separate; see
[the historical audit](release-pr-sync-audit.md) and
[RHAI-19583](https://redhat.atlassian.net/browse/RHAI-19583).
