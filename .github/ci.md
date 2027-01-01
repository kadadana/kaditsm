# Pull request validation

[Pull request checks](workflows/pr-checks.yml) runs on every pull request targeting `main`, including documentation changes. The stable `KadITSM CI` check runs even after an upstream failure. Every upstream job must succeed. Pushing another commit cancels superseded runs for that PR.

| Job | Coverage |
| --- | --- |
| tooling | Python unit tests, a disposable Compose rollback rehearsal, bootstrap shell syntax and dev Compose rendering |
| gateway | Go build, vet, proxy, JWT and consumer tests using the version in `go.mod`, then a Docker build |
| java | Maven verification for Auth on Java 26 and Project on Java 21, the Auth and Gateway session contract, then Docker builds |
| dotnet | Release builds of Tenant, User and Permission, Permission integration tests with PostgreSQL, in-memory SpiceDB and the gRPC host, then Tenant and User image builds |

The [Permission test script](../scripts/ci-permission.sh) runs only on hosted PR runners. It writes the checked-out schema to an ephemeral store, applies EF migrations, starts the host and waits for REST health before testing the gRPC endpoint. Inspect the first failing job for diagnostics. Re-run failed checks after fixing a runner or registry outage.

The [session check](../scripts/ci_sessions.py) runs Auth and Gateway on loopback with a temporary signing key, a disposable PostgreSQL database, two Redis instances and RabbitMQ. It registers synthetic identities, verifies login and tenant boundaries, races two refresh requests, then checks logout, message acknowledgement, Redis expiration and denial of revoked tokens.

## Coverage limits

Tenant and User have no test projects. The session check covers Auth and Gateway. It does not test downstream tenant policies, Kafka provisioning, production health or database recovery. Run the [development checks](../scripts/README.md) on trusted code when those contracts change.

## Runner boundaries

- PR jobs use disposable GitHub-hosted Linux runners, read-only contents access, and checkout without persisted credentials. They have no deployment environment, private network dependency or image push step.
- Keep the default Actions token read-only and require approval for all external fork workflows. Before approving a run, review changes to workflows, actions and invoked code. Reject jobs requesting self-hosted execution, elevated permissions or deployment credentials.
- Limit each production environment to the `main` branch. Only reviewed deployment workflows run on the shared VM. Environment restrictions control access to environment secrets. A repository-level runner is still eligible for jobs that explicitly request its labels, so review workflow changes carefully.
- When adding jobs, include all required jobs in the final check's `needs`. Verify the gate passes on success and fails on failure, cancellation or a skipped job before changing branch protection.

## Merge policy

The `main` branch requires a pull request, an up-to-date branch, resolved conversations and `KadITSM CI` from GitHub Actions. These protections include administrators. Force pushes and deletion are disabled. The solo project requires zero approving reviews. Inspect the diff and address feedback before requesting a merge.

Auto-merge is available per PR. Enable it only after reviewing the changes, deployment triggers and recovery plan. Recheck any subsequent push. Confirm the merged revision and follow the [production runbook](production.md) for every triggered service.
