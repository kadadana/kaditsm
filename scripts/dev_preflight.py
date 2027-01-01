"""Read-only checks for the KadITSM development stack. Run on the Docker VM."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

PROJECT = "dev-kaditsm"
LABEL = "com.docker.compose."
# Planning estimates in MiB for services that still need to start.
MEMORY = {
    "postgres": 256, "redis": 128, "redis2": 128, "rabbitmq": 384,
    "kafka": 384, "spicedb": 256, "spicedb-migrate": 128, "spicedb-schema": 128,
}
BIND_INPUTS = {
    "postgres": ("init-db.sh", "/docker-entrypoint-initdb.d/init-db.sh"),
    "spicedb-schema": ("schema", "/schema"),
}
PUBLISHED_PORTS = {
    "postgres": 1, "redis": 1, "redis2": 1, "rabbitmq": 2, "kafka": 1, "spicedb": 1,
}


class Blocked(Exception):
    """Only fixed diagnostics and validated service names may reach the console."""


def read(*args):
    # Compose errors and inspect output can contain interpolated credentials.
    result = subprocess.run(args, capture_output=True, text=True, timeout=30)
    if result.returncode:
        if args[:2] == ("docker", "compose"):
            raise Blocked("Check the dev Compose file, DEV_* ports, DEV_KAFKA_HOST, PROJECT_DB_PASSWORD "
                          "and SPICEDB_GRPC_PRESHARED_KEY in the dev environment.")
        raise Blocked(f"Cannot run {args[0]}. Check installation and local permissions.")
    return result.stdout.strip()


def check_target():
    expected = os.environ.get("KADITSM_DOCKER_ID")
    if not expected:
        raise Blocked("Set KADITSM_DOCKER_ID from the trusted VM inventory.")
    if os.environ.get("DOCKER_HOST") or read("docker", "context", "show") != "default":
        raise Blocked("Use the VM's default local Docker context without DOCKER_HOST.")
    if read("docker", "info", "--format", "{{.ID}}") != expected:
        raise Blocked("Docker engine ID mismatch. Verify the VM before proceeding.")


def load_config(path):
    if path.name not in ("docker-compose.infra.yml", "docker-compose.yml") or not path.is_file():
        raise Blocked("Select the repository infrastructure file or the standalone dev file.")
    # Reject the root production include before Compose resolves any imports.
    if not path.read_text(encoding="utf-8-sig").startswith("name: dev-kaditsm\n"):
        raise Blocked("Expected the dev-kaditsm infrastructure file. Check the directory.")
    # Do not force -p here. It would mask an unexpected project name.
    config = json.loads(read("docker", "compose", "-f", str(path), "config", "--format", "json"))
    if config["name"] != PROJECT or set(config["services"]) != set(MEMORY):
        raise Blocked("Unexpected project or service list. Compare with docker-compose.infra.yml.")
    if set(config["networks"]) != {"default"}:
        raise Blocked("Expected a single dev default network.")
    for name, service in config["services"].items():
        if set(service.get("networks", {})) != {"default"} or service.get("network_mode"):
            raise Blocked(f"{name} must use only the dev default network.")
        if not service.get("container_name", PROJECT + "-").startswith(PROJECT + "-"):
            raise Blocked(f"Check the dev container name for {name}.")
        binds = [m for m in service.get("volumes", []) if m["type"] == "bind"]
        if name not in BIND_INPUTS:
            if binds:
                raise Blocked(f"Unexpected bind mount for {name}.")
            continue
        source, target = BIND_INPUTS[name]
        directory = path.parent / source
        required = directory / "schema.zed" if source == "schema" else directory
        if (len(binds) != 1 or binds[0]["target"] != target or not binds[0].get("read_only")
                or Path(binds[0]["source"]) != directory or required.resolve() != required
                or not required.is_file() or not os.access(required, os.R_OK)):
            raise Blocked(f"Restore the read-only {source} input beside the dev Compose file.")
    return config


def selected_services(services, requested):
    selected = set()
    pending = list(requested or services)
    while pending:
        name = pending.pop()
        if name not in services:
            raise Blocked("Unknown dependency. Use a service name from the dev file.")
        if name not in selected:
            selected.add(name)
            pending.extend(services[name].get("depends_on", {}))
    return selected


def resource_names(config, kind):
    existing = set(read("docker", kind, "ls", "--format", "{{.Name}}").splitlines())
    names = {}
    for key, spec in config[kind + "s"].items():
        name = spec["name"]
        if spec.get("external") or spec.get("driver_opts") or name != f"{PROJECT}_{key}":
            raise Blocked(f"Unexpected {kind} name or external reference. Check dev isolation.")
        if name in existing:
            labels = json.loads(read("docker", kind, "inspect", "--format", "{{json .Labels}}", name)) or {}
            if labels.get(LABEL + "project") != PROJECT or labels.get(LABEL + kind) != key:
                raise Blocked(f"Existing {kind} has conflicting ownership. Review Compose labels.")
        names[key] = name
    return names


def containers():
    ids = read("docker", "ps", "--all", "--quiet", "--no-trunc").splitlines()
    if not ids:
        return []
    # Do not request environment variables, log contents or command arguments.
    fields = ["Name", "Config.Labels", "State.Status", "HostConfig.PortBindings",
              "NetworkSettings.Networks", "Mounts"]
    template = "\t".join("{{json ." + field + "}}" for field in fields)
    rows = read("docker", "container", "inspect", "--format", template, *ids)
    return [dict(zip(fields, map(json.loads, line.split("\t")), strict=True))
            for line in rows.splitlines()]


def inventory(config, path, networks, volumes, rows):
    states, owners = {}, {}
    services = config["services"]
    expected = {s["container_name"]: n for n, s in services.items() if "container_name" in s}
    for row in rows:
        labels = row["Config.Labels"] or {}
        name = row["Name"].lstrip("/")
        service = labels.get(LABEL + "service")
        own = labels.get(LABEL + "project") == PROJECT and service in services
        state = row["State.Status"]
        if name in expected and (not own or expected[name] != service):
            raise Blocked("Container name collision. Check the dev project's container names.")
        attached = set(row["NetworkSettings.Networks"] or {})
        mounted = {m["Destination"]: m["Name"] for m in row["Mounts"] if m["Type"] == "volume"}
        if own:
            if service in states or labels.get(LABEL + "project.working_dir") != str(path.parent):
                raise Blocked(f"Check duplicate instances or a different Compose directory for {service}.")
            if services[service].get("container_name", name) != name:
                raise Blocked(f"Check the existing container name for {service}.")
            if labels.get(LABEL + "project.config_files") != str(path):
                print(f"NOTE {service} was created with another file. Compare before recreating.")
            if attached - set(networks.values()):
                raise Blocked(f"Check unexpected network attachments for {service}.")
            binds = {m["Destination"]: (m["Source"], m["RW"])
                     for m in row["Mounts"] if m["Type"] == "bind"}
            expected_binds = {}
            for mount in services[service].get("volumes", []):
                if mount["type"] == "volume":
                    if mounted.get(mount["target"]) != volumes[mount["source"]]:
                        raise Blocked(f"Check volume mapping for {service} before recreating.")
                elif mount["type"] == "bind":
                    expected_binds[mount["target"]] = (mount["source"], False)
            if binds != expected_binds:
                raise Blocked(f"Check the existing bind mounts for {service} before recreating.")
            states[service] = state
        elif attached.intersection(networks.values()) or set(mounted.values()).intersection(volumes.values()):
            raise Blocked("A foreign container uses the dev network or volumes. Check isolation.")

        for target, bindings in (row["HostConfig.PortBindings"] or {}).items():
            if not target.endswith("/tcp"):
                continue
            for binding in bindings or []:
                if binding["HostPort"]:
                    owner = (service if own else None, state == "running")
                    owners.setdefault(int(binding["HostPort"]), set()).add(owner)
    return states, owners


def port_issues(services, selected, owners, listeners):
    claims = {}
    for name in sorted(selected):
        ports = services[name].get("ports", [])
        if len(ports) != PUBLISHED_PORTS.get(name, 0):
            yield f"Check the number of published dev ports for {name}."
        for port in ports:
            published = str(port.get("published", ""))
            if (port.get("protocol") != "tcp" or not published.isdecimal()
                    or not 1 <= int(published) <= 65535):
                yield f"Set a fixed TCP port for {name} in the dev environment."
                continue
            number = int(published)
            if number in claims:
                yield f"TCP {number} is duplicated in the selected dev services."
            claims[number] = name
            held = owners.get(number, set())
            if any(owner != name for owner, _ in held):
                yield f"TCP {number} for {name} is configured on another container."
            elif number in listeners and (name, True) not in held:
                yield f"TCP {number} for {name} is already listening on the VM."


def capacity_issues(selected, states, available, disk, extra_memory=0):
    starting = selected - {name for name, state in states.items() if state == "running"}
    memory_needed = 1024 + extra_memory + sum(MEMORY[n] for n in starting)
    disk_needed = 2048 + 512 * len(starting)
    print(f"RAM available {available} MiB, planned minimum {memory_needed} MiB")
    print(f"Docker disk free {disk} MiB, planned minimum {disk_needed} MiB")
    if available < memory_needed:
        yield "Insufficient RAM. Defer startup or select fewer dependencies."
    if disk < disk_needed:
        yield "Insufficient Docker disk space. Review usage before starting dependencies."


def check(path, requested, extra_memory=0):
    check_target()
    config = load_config(path)
    services = config["services"]
    selected = selected_services(services, requested)
    print("Selected dev dependencies including prerequisites: " + ", ".join(sorted(selected)))
    networks = resource_names(config, "network")
    volumes = resource_names(config, "volume")
    states, owners = inventory(config, path, networks, volumes, containers())
    for name in sorted(services):
        print(f"{name}: {states.get(name, 'absent')}")
    listeners = {int(line.split()[3].rsplit(":", 1)[1])
                 for line in read("ss", "-H", "-lnt").splitlines()}
    mem = next(line for line in Path("/proc/meminfo").read_text().splitlines()
               if line.startswith("MemAvailable:"))
    root = read("docker", "info", "--format", "{{.DockerRootDir}}")
    available = int(mem.split()[1]) // 1024
    disk = shutil.disk_usage(root).free // (1024 * 1024)
    issues = list(port_issues(services, selected, owners, listeners))
    issues.extend(capacity_issues(selected, states, available, disk, extra_memory))
    for name in sorted(selected):
        if states.get(name) in ("restarting", "paused", "dead", "removing"):
            issues.append(f"Investigate the state of {name} before startup.")
    if issues:
        raise Blocked("\nBLOCKED ".join(issues))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-f", "--file", type=Path, required=True, help="Explicit dev Compose file")
    parser.add_argument("services", nargs="*", help="Dev services to check (default: all)")
    args = parser.parse_args()
    try:
        check(args.file.resolve(), args.services)
    except Blocked as error:
        print(f"BLOCKED {error}", file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError,
            IndexError, StopIteration, AttributeError, RuntimeError):
        print("BLOCKED Cannot verify local Docker, Compose or host data. "
              "Check the dev inputs, CLI versions and permissions.", file=sys.stderr)
        return 1
    print("PASS No startup conflicts detected. No resources changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
