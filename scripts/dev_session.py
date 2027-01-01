"""Run scoped connectivity checks against existing development containers on the VM."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
import time

import dev_preflight as preflight
from dev_preflight import Blocked, LABEL, PROJECT, read

ORDER = ("postgres", "redis", "redis2", "rabbitmq", "kafka", "spicedb")


def inspect(container):
    return json.loads(read("docker", "container", "inspect", container))[0]


def plan(path, services, requested):
    result = {}
    for name in ORDER:
        if name not in requested:
            continue
        spec = services[name]
        row = inspect(spec["container_name"])
        labels = row["Config"]["Labels"]
        env = dict(entry.split("=", 1) for entry in row["Config"]["Env"])
        expected = dict(spec.get("environment", {}))
        if name == "postgres":
            # Bootstrap-only input. Older initialized volumes already have this role.
            expected.pop("PROJECT_DB_PASSWORD", None)
        bindings = row["HostConfig"]["PortBindings"]
        if (labels.get(LABEL + "project") != PROJECT
                or labels.get(LABEL + "service") != name
                or labels.get(LABEL + "project.working_dir") != str(path.parent)
                or row["Config"]["Image"] != spec["image"]
                or any(env.get(k) != v for k, v in expected.items())
                or {p["published"] for p in spec["ports"]} !=
                   {b["HostPort"] for group in bindings.values() for b in group or []}):
            raise Blocked(f"Existing {name} differs from the dev configuration. Review it first.")
        if row["State"]["Status"] not in ("running", "exited", "created"):
            raise Blocked(f"Unexpected state for {name}.")
        result[name] = row["Id"]
    return result


def address(row):
    return row["NetworkSettings"]["Networks"][PROJECT + "_default"]["IPAddress"]


def probe(name, cid):
    if name in ("redis", "redis2"):
        return read("docker", "exec", cid, "redis-cli", "ping") == "PONG"
    if name == "postgres":
        return read("docker", "exec", cid, "sh", "-ec",
                    'PGPASSWORD="$POSTGRES_PASSWORD" psql -XAtw -h 127.0.0.1 '
                    '-U "$POSTGRES_USER" -d postgres -c "SELECT 1"') == "1"
    if name == "rabbitmq":
        with socket.create_connection((address(inspect(cid)), 5672), timeout=3) as sock:
            sock.sendall(b"AMQP\x00\x00\x09\x01")
            return sock.recv(11, socket.MSG_WAITALL)[7:] == struct.pack(">HH", 10, 10)
    if name == "kafka":
        # ApiVersions v0 on the internal listener, no topic or consumer group writes.
        with socket.create_connection((address(inspect(cid)), 19092), timeout=3) as sock:
            request = struct.pack(">hhih", 18, 0, 1, 3) + b"dev"
            sock.sendall(struct.pack(">i", len(request)) + request)
            reply = sock.recv(14, socket.MSG_WAITALL)
            return len(reply) == 14 and struct.unpack(">ih", reply[4:10]) == (1, 0)
    if name == "spicedb":
        row = inspect(cid)
        env = dict(entry.split("=", 1) for entry in row["Config"]["Env"])
        result = subprocess.run(
            ["docker", "run", "--rm", "--pull=never", "--memory=128m", "--cpus=0.5",
             "--network", PROJECT + "_default", "-e", "ZED_TOKEN", "authzed/zed:latest",
             "schema", "read", "--endpoint", address(row) + ":50051", "--insecure"],
            env={**os.environ, "ZED_TOKEN": env["SPICEDB_GRPC_PRESHARED_KEY"]},
            capture_output=True, timeout=20)
        return result.returncode == 0 and b"definition project" in result.stdout
    raise Blocked("Unsupported service.")


def wait_ready(name, cid):
    for _ in range(120 if name == "kafka" else 60):
        row = inspect(cid)
        if not row["State"]["Running"]:
            raise Blocked(f"{name} exited before becoming ready.")
        try:
            if probe(name, cid):
                print(f"PASS {name} connectivity", flush=True)
                return
        except (Blocked, OSError):
            pass
        time.sleep(2)
    raise Blocked(f"Timed out checking {name}. Review dev configuration.")


@contextmanager
def exclusive(path):
    # Serialize sessions in the active directory, including those using a renamed file.
    import fcntl

    fd = os.open(path.parent, os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Blocked("Another session is using the dev directory.") from None
        yield
    finally:
        os.close(fd)


@contextmanager
def session(path, requested, extra_memory=0):
    with exclusive(path), dependencies(path, requested, extra_memory) as ids:
        yield ids


@contextmanager
def dependencies(path, requested, extra_memory):
    if not requested or not set(requested).issubset(ORDER):
        raise Blocked("Choose existing dev services. Migration and schema jobs are excluded.")
    preflight.check(path, requested, extra_memory)
    services = preflight.load_config(path)["services"]
    selected = preflight.selected_services(services, requested)
    ids = plan(path, services, selected)
    started = []
    try:
        for name, cid in ids.items():
            if not inspect(cid)["State"]["Running"]:
                read("docker", "start", cid)
                started.append((name, cid))
            wait_ready(name, cid)
        yield ids
    finally:
        failed = []
        for name, cid in reversed(started):
            try:
                read("docker", "stop", "--time", "20", cid)
                print(f"Stopped {name}", flush=True)
            except (Blocked, OSError, subprocess.SubprocessError):
                failed.append(name)
        if failed:
            raise Blocked("Check cleanup for " + ", ".join(failed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-f", "--file", type=Path, required=True)
    parser.add_argument("services", nargs="+", choices=ORDER)
    args = parser.parse_args()
    with session(args.file.resolve(), args.services):
        pass


def run(entry):
    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        entry()
    except Blocked as error:
        sys.exit(f"BLOCKED {error}")
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.SubprocessError):
        sys.exit("BLOCKED Check the dev files, Docker daemon, images and dev container state.")


if __name__ == "__main__":
    run(main)
