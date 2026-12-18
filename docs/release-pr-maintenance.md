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

## Explicit ownership annotation and sync

KC-managed PipelineRuns carry this exact annotation in the checked-in KC YAML:

```yaml
metadata:
  annotations:
    rhoai.redhat.com/managed-by: red-hat-data-services/konflux-central
```

Only this exact key/value authorizes pruning. The standard component and
application labels do not confer ownership. Missing annotations, different
repository slugs, and non-PipelineRun resources are not pruned. Application or
component-group model changes therefore do not affect KC ownership.

`sync_pipelineruns.py` removes downstream annotated PipelineRuns whose filenames
are absent from KC, then copies the current KC YAML files. Renames remove the
old annotated name and copy the new one in the same sync commit. Manual retries
need neither Git-history ownership evidence nor a manifest. Copying KC files
still updates matching filenames as before.

Downstream-only PR pipelines are deliberately allowed without an ownership map
or identity allowlist. Absence from KC does not adopt a file. The read-only
`check_release_sync.py` retains same-filename PR-versus-KC-non-PR collision checks
and rejects unsafe/malformed inputs. Pruning decisions belong to the sync
planner alone, not to the collision guard.

### Branch pruning opt-in

The shared policy `tekton-templates/release-pr/sync-policy.yaml` on main contains
`prune_enabled_branches`. Initially only `main` is listed; EA1, GA, and all other
release branches remain copy-only, even when annotated files are present.
Missing policy means no pruning. Invalid policy (including wildcard branch
patterns) fails before modifying files. The planner enforces exact branch
membership inside the script, rather than relying on a workflow condition.
Enabling EA1 later requires an explicit policy update after adoption is verified.

### Adoption before pruning

1. Land the helpers, guard, templates, and annotated main PipelineRuns on main.
2. Land the release workflow and annotated release PipelineRuns.
3. Sync all intended repositories to distribute the annotation. Preserve
   filenames during adoption; an old filename cannot be pruned until its
   downstream copy has the ownership annotation.
4. After confirming adoption, rely on subsequent syncs to propagate deletions
   and renames. Removing or renaming a file before adoption can leave an
   unannotated downstream orphan.

No fallback to component-label ownership is used during adoption. Existing
unannotated stale files (including the early-gate, E2E, and upstream pipelines
found in the broad-label audit) remain untouched. Historical leftovers require
a separately reviewed cleanup or explicit adoption.

Manual `all` discovers repositories currently present in KC. If a repository's
KC directory is entirely removed, a push still schedules it from the deletion
diff; manual retries must select that repository explicitly.

Push matrix selection uses `git diff --no-renames` across the whole push, so both
sides of renames and deletion-only repositories are included. Empty change sets
skip sync. Cross-repository moves publish independently, not atomically. Git
history is used only to select affected repositories.

### Shared sync workflow and branch callers

`.github/workflows/sync-pipelineruns.yml` owns the branch's push triggers, path
filters and manual repository dropdown. Its job calls
`red-hat-data-services/konflux-central/.github/workflows/reusable-sync-pipelineruns.yml@main`,
passing `repository` (default `all`), boolean `dry_run` (default `false`), and
only the named `APP_ID` and `PRIVATE_KEY` secrets. Both workflows grant the
GitHub token only `contents: read`; publication still uses the existing App token.

The reusable workflow owns matrix setup, component-job concurrency, release
collision checks, reconciliation and publication. GitHub supplies the caller's
context: matrix selection uses its event SHA and push `before`, while publication
uses its latest source branch and the same component target branch. Referencing
`@main` selects the implementation; it does not make `main` the source or target
for a release caller. Dry runs still reconcile and create local commits but do
not push. Concurrency belongs only to the reusable component jobs, not callers.

Main adopts the reusable workflow first. Existing release workflows are unchanged
until their own caller migration is reviewed. A caller migration alone does not
adopt ownership or enable pruning; annotation rollout and the exact branch
allowlist remain separate decisions. EA1 remains copy-only. Dispatch dropdowns
remain branch-local and continue to be maintained by the repository-list updater.

Updates to the reusable workflow affect every migrated caller through `@main`.
Helpers and policy already come from `main`, so pinning only workflow YAML would
not freeze behavior. Review shared changes for all migrated branches. Local
validation can exercise the candidate YAML and helpers, but an actual `@main`
call uses the merged implementation; never dispatch a candidate publishing run
as a way to validate an unmerged implementation. After merging, verify main's
publication and a fresh manual dry run before migrating EA1.

### Concurrent and delayed sync runs

Repository selection stays pinned to each triggering event so a later push to a
different repository cannot discard pending work. Publishing jobs serialize per
component repository and target branch, not per workflow run. Once a job acquires
that concurrency slot, it checks out the **latest source branch tip** and the
current component branch before validating, reconciling, committing, and pushing.
The sync commit records the source SHA actually checked out, not the event SHA.

GitHub does not guarantee queue order and can replace pending jobs in the same
concurrency group. A replacement publishing job covers the same component branch
and reads its latest desired state, so it also incorporates the superseded job's
changes. Different component repositories and branches have independent groups;
manual publishing and automatic publishing share the same group. Dry runs have
a separate group so they cannot displace a pending publishing job.

Do not revert the publishing checkout to the triggering SHA: a delayed old event
could otherwise start from a newer component commit and successfully push a
reversal of a rename or deletion. Ordinary non-fast-forward protection only
catches a target update that happens after the target checkout; it does not
catch this stale-source case. No force push or stale-plan retry is used.

When rolling out this workflow change, drain or cancel running or queued jobs
created under the old workflow before relying on the new serialization. Rerunning an old event may
reuse its old workflow definition; use a fresh dispatch from the updated branch
to retry publication after the rollout. This does not change release pruning
opt-in or the explicit ownership-annotation requirement.

Sync's existing manual `dry_run` still skips publication, not its local sync
commit. Use it only after reviewing the KC diff. No new publication permissions
or automatic KC PR creation are introduced by this change.

Template enforcement of the annotation is initially main-only; other branches
preserve their existing annotation value or its absence. Updating main's policy
therefore does not require older releases to adopt the marker.

## Migration provenance

The one-time component backflow is recorded in each release's
`docs/release-pr-backflow.json`, including original source SHAs/hashes and explicit
refreshes or normalizations. It is historical provenance, not ongoing
bidirectional synchronization or a validation-time byte-equality requirement.

The one-time legacy tenant cleanup remains separate; see
[the historical audit](release-pr-sync-audit.md) and
[RHAI-19583](https://redhat.atlassian.net/browse/RHAI-19583).
