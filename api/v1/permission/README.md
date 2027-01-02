# Permission service

The .NET host serves REST administration over HTTP/1 and permission checks over HTTP/2. Production publishes only REST on VM loopback at port 8085. Trusted services on `kaditsm-network` can use `permission-service:9085` for `permission.v1.PermissionCheck/Check`. There is no Gateway route. Keep the Docker network private. The gRPC method trusts internal callers to select the correct subject and resource. It has no caller authentication or tenant field.

## Authorization

REST requires an Auth RS256 access token with the configured issuer, audience `kaditsm-api`, expiration, subject, token ID, tenant and role. The host reads the internal JWKS over the private bridge. Previously issued access tokens without the audience need renewal before calling Permission. Production sets `Auth__BaseUrl` to Auth's internal address. Permission forwards the verified bearer to the caller's identity endpoint and requires a matching, active identity before allowing management requests. Revocation or an unavailable Auth service prevents access.

The platform administrator relationship in SpiceDB controls global administration. No production administrator is seeded. A tenant claim or an identity role string alone cannot grant administrative rights. Project managers need explicit relationships and can grant only actions they hold. Role definitions are global. Using another tenant's user ID without a grant must return denied. The application calling gRPC must verify resource ownership and derive the subject from authenticated identity. The [tenant review](../../../.github/tenancy.md) describes why grants alone cannot enforce admission or project ownership.

Return the consistency token from a REST write in the subsequent gRPC check. An absent token permits a cached read. A fully consistent read uses `@full`. PostgreSQL stores roles, bindings and audit entries. SpiceDB stores relationships. These stores do not share a transaction. After a failed write, inspect both the binding and its relationships before retrying.

## Deployment

[Deploy Permission](../../../.github/workflows/deploy-permission.yml) runs for host, workflow or shared schema changes. Use the main-only `permission-prod` environment. Set the same `JWT_ISSUER` variable as Auth. Provision independent random hex secrets for `POSTGRES_PASSWORD`, `PERMISSION_PASSWORD`, `SPICE_PASSWORD` and `SPICE_TOKEN`. Never put these values in the checkout. Database passwords initialize a fresh volume only. Rotate database credentials in PostgreSQL and the environment together.

The private PostgreSQL instance hosts separate `permission_db` and `spice_db` databases with distinct owners. The SpiceDB migration job precedes the server. The schema job loads [schema.zed](../../../schema/schema.zed) after gRPC readiness. The host applies pending EF migrations when `Database__MigrateOnStartup=true`. Check schema compatibility and backups before rolling out changes to either store. The [production runbook](../../../.github/production.md) covers health, verification and image recovery.

## Integration tests

Use disposable PostgreSQL and SpiceDB instances. Apply the EF migrations and load the shared schema. Tests write relationships, platform administrators and role data. Never target a shared production store. Set the database connection and SpiceDB endpoint and token in the test process and the host. Use a fresh Development host for each run with REST 8085, gRPC 9085, issuer `kaditsm-ci`, audience `kaditsm-api` and JWKS URL `http://127.0.0.1:18080/.well-known/jwks.json`. Leave port 18080 free for the temporary signing fixture. Run `dotnet test PermissionService.slnx`. The hosted [test setup](../../../scripts/ci-permission.sh) uses the same contract.
