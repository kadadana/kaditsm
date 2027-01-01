# Development preflight

Run [dev_preflight.py](dev_preflight.py) on the shared Linux Docker VM before starting development dependencies. It requires Python 3.11+, Docker CLI with Compose, `ss`, and permission to inspect the local Docker engine and its data filesystem. It only reads configuration and runtime state.

## Run it

1. From a trusted workstation context for the intended VM, obtain the engine ID with `docker --context <trusted-context> info --format '{{.ID}}'`. Set `KADITSM_DOCKER_ID` in the VM session to that expected ID. Keep it outside the repository. Deriving the expected ID from the engine under test would defeat the check.
2. On the VM use the default local context with `DOCKER_HOST` unset. Check `docker compose ls --all` for the existing dev project directory. Use the trusted dev environment in that directory. Compose must resolve the entire file, including the Kafka host, development ports, project database password and SpiceDB key, even for a subset of services.
3. Choose **one** command from the examples. Use the standalone directory for the existing VM deployment. In a checkout, the root `docker-compose.yml` includes production services and is rejected.

```sh
# Existing standalone dev directory, with the script available from a checkout
python3 -B /path/to/checkout/scripts/dev_preflight.py -f docker-compose.yml postgres redis

# Repository root when that checkout is the active dev directory
python3 -B scripts/dev_preflight.py -f docker-compose.infra.yml spicedb-schema
```

A local checkout can also stream the script over an existing trusted SSH connection. Set `VM` to the SSH alias and `DEV_DIR` to the verified standalone directory. This example assumes a simple absolute path without spaces or shell metacharacters.

```sh
engine=$(docker --context "$TRUSTED_CONTEXT" info --format '{{.ID}}') &&
ssh "$VM" "cd '$DEV_DIR' && KADITSM_DOCKER_ID='$engine' python3 -B - -f docker-compose.yml postgres redis" < scripts/dev_preflight.py
```

Use Compose service names. `redis` is for the gateway and `redis2` is for auth. Dependencies are included transitively. Omitting services checks the full stack. The script expects the current dev file layout, including the first line `name: dev-kaditsm`, the read-only bootstrap script, and the schema directory. Keep the service list, ports and estimates in sync when changing that layout.

## Interpret the result

- **PASS** (exit 0) means the checks found no startup conflict at that moment. Review any notes about earlier Compose filenames before recreating containers. Compare the standalone files against [the repository infrastructure file](../docker-compose.infra.yml), [bootstrap script](../init-db.sh), and [schema](../schema/schema.zed).
- **BLOCKED** (nonzero) means defer startup. Check the target, dev inputs, resource owners or capacity indicated. Resolve conflicts in development. Preserve production resources and existing volumes.
- Project identity, network and volume ownership, and bind mounts are checked across the stack. Port checks cover the selected services and their dependencies. A port reserved by another container counts as a conflict even if that container is stopped. A selected service's own running binding is allowed. TCP checks conservatively treat different host addresses as sharing the same port.
- The tool reports container states. It does not start services, check application readiness, apply migrations, load schemas or guarantee future capacity.

## Capacity estimates

Compare Linux `MemAvailable` and free space on Docker's data filesystem with the estimated minimums below. These are planning allowances for the shared VM. Actual peaks, image downloads, database growth, logs, and concurrent builds can require more.

| Resource | Reserve | Additional allowance for each selected service that is not running |
| --- | --- | --- |
| RAM | 1,024 MiB | 384 MiB each for Kafka and RabbitMQ, 256 MiB each for PostgreSQL and SpiceDB, 128 MiB each for Redis instances and one-shot jobs |
| Disk | 2,048 MiB | 512 MiB per service |

For example, checking `spicedb-schema` with everything stopped includes PostgreSQL, migration, SpiceDB, and schema loading. The estimates are 1,792 MiB of available RAM and 4,096 MiB of free disk. Leave additional headroom for any application processes or builds. When capacity is tight, check a smaller group and recheck before the next startup.

## Development sessions

Use [dev_session.py](dev_session.py) in the verified dev directory on the VM. Set the same engine ID as for the preflight. Run one session at a time. Use the appropriate file for the active directory.

```sh
# Standalone deployment
python3 -B /path/to/checkout/scripts/dev_session.py -f docker-compose.yml postgres redis redis2
python3 -B /path/to/checkout/scripts/dev_session.py -f docker-compose.yml rabbitmq kafka
python3 -B /path/to/checkout/scripts/dev_session.py -f docker-compose.yml spicedb
```

The helper runs the preflight, checks existing container identities and configuration, and starts stopped dependencies by ID. It checks a PostgreSQL query, Redis PING, an AMQP handshake, Kafka ApiVersions and an authenticated SpiceDB schema read as applicable. SpiceDB requires the local `authzed/zed:latest` client image and a migrated store containing the project schema. One-shot migrations and schema writes are excluded. The helper stops only the containers it started, in reverse order, including on a failed check. After an interrupted SSH connection, check actual states before retrying.

For a new stack, provision the dependencies separately with the explicit development Compose file. A session cannot create missing dependencies or update a container's health check. Kafka probes use the internal listener on 19092. Reconcile older container configurations separately before relying on Docker's health status.

## Project database

Set a unique `PROJECT_DB_PASSWORD` in the private dev environment before rendering Compose. Keep the file accessible only to its owner. On a fresh PostgreSQL volume, [init-db.sh](../init-db.sh) provisions `project_user` and `project_db`. Existing volumes skip entrypoint scripts. To add the project database to an initialized dev server, first verify the target, run the preflight, start dev PostgreSQL if needed, and export the intended project password in the shell. From the repository root use the following command.

```sh
docker exec -i -e PROJECT_DB_PASSWORD dev-kaditsm-postgres bash -s -- --project-only < init-db.sh
```

This leaves other services and existing passwords alone. It rejects an unexpected database owner. Check the project login with its existing credential and stop PostgreSQL if you started it. Never reset a volume to bootstrap a missing database.

## Application startup checks

Build trusted sources on the workstation with Python 3.11+, JDKs 21 and 26, Go 1.27.1 and .NET 10. Set `JAVA_21_HOME` and `JAVA_26_HOME` to the respective JDK directories. Run [package_dev.py](package_dev.py) from the repository root with a new archive path outside the repository. It packages Linux x86-64 assets. The development publish imports [dev-runtime.targets](dev-runtime.targets) to use Microsoft.Bcl.Cryptography 10.0.16 with NuGet auditing enabled. Production builds do not import this file. Packaging skips Java tests. Run service tests separately when changing application code.

```sh
python3 -B scripts/package_dev.py /path/outside/checkout/dev-apps.tar.gz
```

Transfer the trusted archive and the three Python files `dev_preflight.py`, `dev_session.py`, and `dev_smoke.py` to a private temporary directory on the VM. Extract the archive there. Set `ARTIFACTS` to its absolute path. Ensure OpenSSL and the runtime images are available locally. The checks use `alpine:3.23`, `eclipse-temurin:26-jre-alpine`, `eclipse-temurin:21-jre-alpine`, and `mcr.microsoft.com/dotnet/aspnet:10.0.16`. Allow additional memory for one application at a time (128 MiB for gateway, 512 MiB for .NET or 768 MiB for Java).

```sh
# Run from the active standalone dev directory with KADITSM_DOCKER_ID set.
python3 -B "$ARTIFACTS/dev_smoke.py" -f docker-compose.yml --artifacts "$ARTIFACTS" project permission
python3 -B "$ARTIFACTS/dev_smoke.py" -f docker-compose.yml --artifacts "$ARTIFACTS" auth gateway tenant user
```

Each check runs one temporary application on the development network without publishing a host port. The application may initialize dev tables, run its normal startup migrations or declare messaging resources. Auth uses an ephemeral signing key. Other services use a loopback JWKS address and user uses a separate smoke-test consumer group and topic. The checks cover startup and HTTP health only. They do not establish authenticated routing, message delivery or authorization. Remove the temporary artifacts after verification and check production health.

## Tests

Run `python3 -B -m unittest discover -s scripts -v` from the repository root. Tests use simulated Docker and host data and require no running daemon.
