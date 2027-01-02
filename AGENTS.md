# KadITSM agent guide

KadITSM is a solo learning project for building a multi-tenant project and issue tracker. Each service practices a different backend ecosystem or architecture. Preserve those differences and keep changes practical for the existing Proxmox Docker VM.

## Language and ownership

- Use English for code, comments, tests, examples, documentation, UI text, API messages, logs, issues, board items, branches, commits, PRs, and reviews.
- Preserve user-supplied content. Treat changes to published identifiers, payloads, or stored values as compatibility changes.
- The owner sets product priorities. Handle routine implementation, refactoring, GitHub work, testing, deployments, and verification autonomously within the agreed scope.
- Agree on major architecture or technology changes with the owner before implementation. Get explicit approval before deleting production data or applying a migration that is difficult to reverse.

## From issue to deployment

1. Check the [KadITSM Development Roadmap](https://github.com/users/kadadana/projects/1) and existing issues. Reuse a matching issue or create one with scope, acceptance criteria, and a verification plan. Link it to the board. Report missing access.
2. Follow the board's fields and automations. Keep planned work in **Backlog** or **Ready**. Move active work to **In progress**. Branch from current `main` as `<issue-number>-<kebab-case-summary>`. Never push implementation changes directly to `main`.
3. Keep the diff focused. Verify affected services and their contracts in development. Review the diff, including generated files and deployment triggers. Report incomplete or blocked checks.
4. Open a PR into `main` with a closing reference such as `Closes #123`, a summary, test results, outstanding checks, and any migration, deployment, or rollback considerations. Track it as **In review**.
5. Resolve review requests and failed checks. Merge when the acceptance criteria are met, relevant tests pass, and required reviews and checks are satisfied.
6. Verify the merge, issue closure, and **Done** status. For each triggered deployment, check the workflow result, service health, and a relevant smoke test. Report deployment failures separately from merge results.

**Deployment triggers.** The `deploy-*.yml` workflows in [.github/workflows](.github/workflows) run on a self-hosted runner after pushes to `main` that touch `api/v1/<service>/**` or `.github/workflows/deploy-<service>.yml`. Changes to `schema/schema.zed` also deploy Permission. Even a comment in a service directory can trigger production deployment. The deploy jobs build and wait for health checks. Run tests before merging.

**Pull request checks.** [PR validation](.github/workflows/pr-checks.yml) runs all six services and development tooling on GitHub-hosted runners. Require a successful `KadITSM CI` result on the current PR revision before merging. Keep this check name stable and run the workflow on every PR to `main`. See [CI coverage and runner boundaries](.github/ci.md).

**Production operations.** Follow the [production runbook](.github/production.md) for service probes, log rotation and application recovery. Manual dispatch of a deploy workflow restores a saved image. Use the separate Production health workflow for read-only checks.

## One Docker VM for development and production

Use the existing Docker VM for both environments. Do not provision additional VMs. Keep the host address, SSH configuration, credentials, and environment files outside the repository.

- **Before starting work**, verify the Docker endpoint, Compose project, published ports, network, volumes, configuration source, available RAM, and free disk. Check which containers were already running. Never print secrets or commit `.env` files.
- **Development** uses the `dev-kaditsm` project in [docker-compose.infra.yml](docker-compose.infra.yml). Select that file explicitly. The root [docker-compose.yml](docker-compose.yml) includes production service definitions. Running plain `docker compose up` from the repository root can affect production.
- **Production** uses per-service Compose files, GitHub environments named `<service>-prod`, and the shared `kaditsm-network` bridge. Keep dev networks, volumes, ports, databases, broker data, and secrets separate. Keep untrusted PR code off the production runner.
- **On demand**, start only the dev dependencies needed for the task. Stop only those started for the task. Preserve volumes and avoid host-wide cleanup. Recheck production health after infrastructure changes.
- **Resource limits** matter on this host. Preserve the existing JVM and .NET GC settings, CPU and memory limits, Kafka heap bounds, and RabbitMQ scheduler settings. Check the affected Compose file before changing them.

Before starting dev dependencies, run the [read-only preflight](scripts/README.md) on the VM. Use the active dev directory and select only the services needed. For manual inspection from a repository checkout on the VM, load the intended dev environment first. The bind mounts for [init-db.sh](init-db.sh) and [schema](schema) must resolve on the Docker host.

```sh
docker context show
docker compose ls --all
docker compose -p dev-kaditsm -f docker-compose.infra.yml config --quiet
docker compose -p dev-kaditsm -f docker-compose.infra.yml ps --all
```

The existing VM uses a standalone dev directory where the infrastructure file is named `docker-compose.yml`. Check the working directory and config file reported by `docker compose ls --all` before using that copy. Compare it with the repository's infrastructure file and verify the bind mounts before recreating containers.

The dev stack provides PostgreSQL, separate gateway and auth Redis instances, RabbitMQ, Kafka, and SpiceDB with migration and schema loading. Check the existing database state before relying on the bootstrap script. It initializes a fresh database volume and does not migrate existing volumes.

## Service boundaries

Use the implementation, manifests, and Compose files to check the roadmap in [README.md](README.md). Keep one database per service. Communicate through REST, gRPC, or events. Never query another service's tables.

| Service | Stack | Design and ownership |
| --- | --- | --- |
| [Auth](api/v1/auth) | Java 26, Spring Boot 4.1.1 | Hexagonal. Keep identity and session logic in the domain and application layers. Use ports for PostgreSQL, Redis, signing, and RabbitMQ. |
| [Gateway](api/v1/gateway) | Go 1.27.1 | Thin HTTP reverse proxy. Keep startup in `cmd/gateway` and routing, JWT checks, and revocation handling in `internal`. |
| [Tenant](api/v1/tenant) | .NET 10 | Single-project hexagonal service. Keep the registry domain, application ports, and adapters separate. |
| [User](api/v1/user) | .NET 10 | Clean Architecture. API references Application and Infrastructure. Infrastructure references Application and Domain. Application references Domain. Domain has no project dependencies. Warnings are errors. |
| [Project](api/v1/project) | Java 21, Spring Boot 4.1.1 | Layered. Follow controller → service → repository. Manage PostgreSQL schema changes with Flyway. |
| [Permission](api/v1/permission) | .NET 10 | Hexagonal. Separate REST and gRPC inbound adapters from PostgreSQL and SpiceDB outbound adapters. The host wires them together. |

## Cross-service contracts

- **Identity.** Auth signs RS256 JWTs and serves `/.well-known/jwks.json`. Check issuer, signature, expiration, and the `sub`, `jti`, `tenant_id`, and `role` claims across login, refresh, and logout. Set `MapInboundClaims = false` in .NET when reading raw claim names. Preserve the bearer token through the gateway and derive forwarded identity from verified claims.
- **Tenancy.** Test cross-tenant access as well as the happy path. The user service uses `TenantMiddleware`, `ITenantContext`, and an EF Core query filter. Verify each service's enforcement independently.
- **Permissions.** Keep [schema.zed](schema/schema.zed), `ActionCatalog`, and `BindingExpansion` in [Roles.cs](api/v1/permission/src/Domain/Roles.cs) aligned. Exercise both REST role administration and gRPC `permission.v1.PermissionCheck/Check` when changing role semantics. Check consistency requirements for reads after writes.
- **Token revocation.** Auth publishes to RabbitMQ exchange `auth.token.exchange` with routing key `auth.token.blacklisted`. Gateway consumes `gateway.token.blacklist.queue`. Check the access token ID, expiration, Redis lifetime, and acknowledgement behavior together.
- **Lifecycle events.** Tenant publishes to RabbitMQ exchange `tenant.events`. User consumes Kafka topic `identity.created` in group `user-service`. Verify producer and consumer availability, serialization, retries, and duplicate delivery before claiming end-to-end coverage.

## Verification

Run each command from its service directory. On Windows use `.\mvnw.cmd` for Maven. On Unix use `sh ./mvnw`. Configure development dependencies before running integration or application context tests.

| Directory | Commands | Notes |
| --- | --- | --- |
| `api/v1/auth` | `.\mvnw.cmd clean package` | Check the Java version and test configuration. |
| `api/v1/gateway` | `go build ./cmd/gateway` and `go test ./...` | Check whether the affected packages contain tests. |
| `api/v1/tenant` | `dotnet build TenantService.csproj` | Check the affected HTTP endpoints separately. |
| `api/v1/user` | `dotnet build UserService.slnx` | Verify tenant filtering on profile changes. |
| `api/v1/project` | `.\mvnw.cmd clean package` | Provide a dev database and JWT configuration. |
| `api/v1/permission` | `dotnet build PermissionService.slnx` and `dotnet test PermissionService.slnx` | Follow the [integration test setup](api/v1/permission/README.md) with disposable data, a fresh Development host on ports 8085 and 9085, and port 18080 free for the test issuer. |

Use `/actuator/health` for Spring Boot and `/health` for Go and .NET. Preserve each API's error format. Auth, user, and permission REST use problem details. Project uses `error`, tenant uses `message`, gateway uses `http.Error`, and permission gRPC maps exceptions to status codes.
