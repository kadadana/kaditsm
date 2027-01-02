"""Check production HTTP contracts and manage one application image at a time."""

import argparse
import http.client
import json
import os
import subprocess
import sys
from pathlib import Path


API = Path(__file__).resolve().parents[1] / "api" / "v1"
PROBES = {
    "auth": ("/actuator/health", "/.well-known/jwks.json", 200),
    "gateway": ("/health", "/api/v1/tenants", 401),
    "project": ("/actuator/health", "/projects", 401),
    "tenant": ("/health", "/00000000-0000-0000-0000-000000000000", 401),
    "user": ("/health", "/users/me", 401),
    "permission": ("/health", "/v1/roles", 401),
}


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=15).strip()


def inspect_app(app):
    name = "gateway" if app == "gateway" else f"{app}-service"
    # Request only operational metadata. The full inspect response contains secrets.
    template = (
        '{{index .Config.Labels "com.docker.compose.project"}} '
        '{{index .Config.Labels "com.docker.compose.service"}} '
        '{{.State.Health.Status}} {{.Image}} {{json .NetworkSettings.Ports}}'
    )
    result = docker("container", "inspect", "--format", template, name)
    project, service, health, image, ports = result.split(" ", 4)
    if project != app or service != f"{app}-service":
        raise ValueError("unexpected Compose project or service")
    if health != "healthy":
        raise ValueError(f"Docker health is {health}")
    bindings = json.loads(ports)
    if app == "permission":
        published = {key: value for key, value in bindings.items() if value}
        if published != {"8085/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8085"}]}:
            raise ValueError("Permission must publish only loopback REST")
        return image, 8085
    key = "8082/tcp" if app == "tenant" else "8080/tcp"
    for binding in bindings.get(key) or []:
        if binding["HostIp"] in ("0.0.0.0", "127.0.0.1"):
            return image, int(binding["HostPort"])
    raise ValueError("missing loopback-accessible port")


def probe(port, path, expected):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        if response.status != expected:
            raise ValueError(f"{path} returned {response.status}, expected {expected}")
        if path == "/.well-known/jwks.json":
            data = json.loads(response.read(65536))
            keys = data.get("keys") if isinstance(data, dict) else None
            if not isinstance(keys, list) or not any(
                isinstance(key, dict) and key.get("kty") == "RSA" for key in keys
            ):
                raise ValueError("no RSA key in JWKS")
    finally:
        connection.close()


def verify(app):
    image, port = inspect_app(app)
    health, path, status = PROBES[app]
    probe(port, health, 200)
    probe(port, path, status)
    print(f"{app} healthy, {path} returned {status}, image {image}", flush=True)
    return image


def release(app, rollback_id=None):
    service = f"{app}-service"
    previous = f"kaditsm-rollback/{app}:previous"
    compose = ["docker", "compose", "-p", app, "-f", "docker-compose.yml"]
    up = ["up", "-d", "--wait", "--wait-timeout", "45" if app == "gateway" else "180"]
    override = None
    if rollback_id is not None:
        if not rollback_id or rollback_id != docker("image", "inspect", "--format", "{{.Id}}", previous):
            raise ValueError("requested image does not match the saved local image")
        override = json.dumps({"services": {service: {"image": previous}}})
        compose.extend(["-f", "-"])
        up.extend(["--no-build", "--pull", "never", "--no-deps", "--force-recreate"])
    else:
        # Keep the last verified image if a failed deployment is retried.
        try:
            current = verify(app)
        except (OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError):
            print(f"{app} has no verified running image, leaving the rollback tag unchanged")
        else:
            docker("image", "tag", current, previous)
            print(f"Saved {previous} at {current}", flush=True)
        up.append("--build")
    subprocess.run([*compose, *up, service], cwd=API / app, input=override, text=True, check=True)
    deployed = verify(app)
    if rollback_id is not None and deployed != rollback_id:
        raise ValueError("running image differs from the requested rollback image")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "deploy", "rollback"])
    parser.add_argument("app", choices=list(PROBES), nargs="?")
    args = parser.parse_args()
    if args.action != "check":
        event = "push" if args.action == "deploy" else "workflow_dispatch"
        if (not args.app or os.getenv("GITHUB_REF") != "refs/heads/main"
                or os.getenv("GITHUB_EVENT_NAME") != event
                or os.getenv("RUNNER_ENVIRONMENT") != "self-hosted"):
            parser.error("a production release requires one service and a trusted main workflow")
    failed = False
    for app in [args.app] if args.app else PROBES:
        try:
            if args.action == "check":
                verify(app)
            elif args.action == "rollback":
                release(app, os.getenv("ROLLBACK_IMAGE", ""))
            else:
                release(app)
        except (OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as error:
            detail = str(error) if type(error) is ValueError else type(error).__name__
            print(f"{app} failed: {detail}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
