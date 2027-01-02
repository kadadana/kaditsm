# Production operations

## Verify a release

Match the merged commit to every triggered Deploy workflow. Each job uses the service's GitHub environment on the shared runner. The [release script](../scripts/production.py) tags the running image only when its Docker and HTTP checks pass. Compose builds the application, reconciles its dependencies and waits for health. Check the job result and the final image ID. A failed job can leave a new container running.

| Application | Health response | Additional read-only request |
| --- | --- | --- |
| Auth | `/actuator/health` 200 | `/.well-known/jwks.json` 200 with an RSA key |
| Gateway | `/health` 200 | `/api/v1/tenants` 401 |
| Project | `/actuator/health` 200 | `/projects` 401 |
| Tenant | `/health` 200 | `/00000000-0000-0000-0000-000000000000` 401 |
| User | `/health` 200 | `/users/me` 401 |
| Permission | `/health` 200 | `/v1/roles` 401 |

The probes use the published loopback ports without credentials. A 401 checks the authentication boundary. It does not cover authenticated requests, tenant isolation or event delivery.

After a Gateway or Auth release, also check `GET /api/v1/auth/.well-known/jwks.json` through Gateway. Verify that the public key set matches Auth, and check the consumer count and pending deliveries on `gateway.token.blacklist.queue`. See the [Gateway contract](../api/v1/gateway/README.md) for broker permissions. Keep the gateway issuer aligned with Auth and use the service DNS name on the shared network for JWKS. Do not create production identities for smoke tests.

Session rotation uses a conditional database update. Older Auth images checked Redis alone for rotated refresh tokens. Avoid a downgrade that could accept an already rotated refresh token. Use a forward fix when reverting would lose those checks. A rollback of Gateway also keeps the currently mounted routes file.

After an Auth or User provisioning release, verify the [profile delivery checks](../api/v1/user/README.md) with read-only queries. Keep the outbox and User schema intact on rollback. Older Auth images do not enqueue registrations, so prefer a forward fix to avoid a gap in profile coverage.

For [Permission](../api/v1/permission/README.md), verify only `127.0.0.1:8085` is published. Confirm that the migration and schema jobs exited successfully. Health queries the role table and checks the platform permission in SpiceDB. Verify gRPC separately from a trusted internal client using an unassigned test subject and a fully consistent read. Never seed administrators as a smoke test. An image rollback preserves both databases and the SpiceDB schema. On the first deployment there is no previous image. Stop only the affected application if necessary and fix forward.

Before restoring an Auth image, verify it issues `kaditsm-api` access tokens on login and refresh. Earlier images leave Permission REST unavailable to new sessions even when both HTTP health probes pass. The hosted session contract verifies authenticated reads and logout against the current Auth image sources.

## Monitor and investigate

[Production health](workflows/production-health.yml) runs hourly at minute 17 UTC and accepts manual runs on `main`. It checks all six applications, reports each failure and fails the job if any check fails. Use Actions run history and account notification preferences for alerts. Check the runner separately if runs stay queued. A VM outage also takes this monitor offline.

From a trusted checkout on the VM, run `python3 scripts/production.py check` or append a service name. Confirm the Docker context first. Investigate only the affected container. For example, use `docker logs --since 10m --tail 100 tenant-service` privately. Redact credentials and personal data before sharing any excerpt. Never publish raw logs or environment dumps.

Each application uses Docker's JSON file driver with three 10 MiB files including the current file. Rotation takes effect on container recreation. Database, broker and host logging policies are unchanged.

## Recover one application

1. Identify the failed release and stop overlapping releases of that service. Check whether the previous binary works with the current schema, secrets, environment and mounted files. Gateway uses the current routes file. If incompatible, prepare a forward fix or a reviewed revert. Get owner approval before deleting production data or applying a hard-to-reverse migration.
2. Find the `Saved` line in the job and compare the full image ID with the local tag. For Tenant, run `docker image inspect --format '{{.Id}}' kaditsm-rollback/tenant:previous` on the VM. A retry without a healthy baseline leaves any older tag untouched. Verify its provenance before use. A missing image requires a reviewed rebuild.
3. In Actions, open the affected **Deploy** workflow, select **Run workflow** on `main` and enter the verified full `sha256:` ID. Manual dispatch is a rollback. It refuses a mismatched image and uses the current Compose configuration to recreate only that application, without a build, pull or dependency restart.
4. Confirm the restored image ID, service probes, dependency health and expected volumes. Record the result in the issue. Reconcile `main` through a PR before the next deployment. Image recovery cannot reverse a database migration.
