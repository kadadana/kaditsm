# Development preflight

Run [dev_preflight.py](dev_preflight.py) on the shared Linux Docker VM before starting development dependencies. It requires Python 3.11+, Docker CLI with Compose, `ss`, and permission to inspect the local Docker engine and its data filesystem. It only reads configuration and runtime state.

## Run it

1. From a trusted workstation context for the intended VM, obtain the engine ID with `docker --context <trusted-context> info --format '{{.ID}}'`. Set `KADITSM_DOCKER_ID` in the VM session to that expected ID. Keep it outside the repository. Deriving the expected ID from the engine under test would defeat the check.
2. On the VM use the default local context with `DOCKER_HOST` unset. Check `docker compose ls --all` for the existing dev project directory. Use the trusted dev environment in that directory. Compose must resolve the entire file, including the Kafka host, development ports and SpiceDB key, even for a subset of services.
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

## Tests

Run `python3 -B -m unittest discover -s scripts -v` from the repository root. Tests use simulated Docker and host data and require no running daemon.
