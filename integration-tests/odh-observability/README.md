# Downstream observability candidate E2E

This component-level gate runs monitoring E2E on an ephemeral OpenShift
cluster. It deploys the observability Helm chart in standalone mode; it does not
test RHOAI's OLM installer or DSCI propagation.

The pipeline requires exactly one entry for the configured component in the
Konflux snapshot and checks that its source revision matches the triggering
build. It will not resolve an image tag, use an upstream image, or silently
skip the test. One normalized `repository@sha256:digest` task result is used
for both Helm and `E2E_TEST_DOWNSTREAM_IMAGE`. The pipeline uses the same
[`rhoai-task-toolset:odh-observability` image](https://github.com/opendatahub-io/odh-konflux-central/tree/main/integration-tests/odh-observability)
as the upstream integration test for Go, `oc`, and Helm.

## Register the required check

1. Merge [opendatahub-io/odh-observability#260](https://github.com/opendatahub-io/odh-observability/pull/260)
   before enabling this check. `test-revision` defaults to the trusted upstream
   `main` branch and must contain `make e2e-test-monitoring-downstream`. Use a
   reviewed upstream commit for `test-revision` if the tenant pins test sources.
2. In the Konflux tenant namespace, provision the `odh-observability-e2e-pull`
   `kubernetes.io/dockerconfigjson` secret. Use credentials with read-only
   access scoped to `quay.io/rhoai/odh-observability-rhel9`; the credential is
   copied to the ephemeral guest cluster. Use the tenant's approved mechanism
   to create the secret; do not add its contents to Git.
3. Register `scenario-example.yaml` from the tenant configuration for your
   application and exact observability component. The example uses the names
   in the current downstream component PipelineRun. For future applications,
   update `spec.application`, the `component_…` context, and the
   `component-name` parameter together. Do not mark the scenario optional for
   release. Where a PR check is required for merges, also require the emitted
   scenario check in the downstream repository's branch rules.
4. Run one downstream PR with the scenario enabled. Confirm both that the
   matching snapshot image passes the preflight and that an invalid or missing
   candidate fails instead of falling back. The HyperShift cluster profile,
   management cluster, private pull permissions, and OLM catalog access must
   be available in the test tenant.

The example is not automatically applied by the component PipelineRun sync.
