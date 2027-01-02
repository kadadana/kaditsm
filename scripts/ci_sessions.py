"""Run the session contract in the Auth check with disposable hosted services."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request

from session_contract import check_sessions
from profile_contract import check_profiles
from tenant_contract import check_tenants
from production import verify


def docker(*args):
    return subprocess.check_output(["docker", *args], timeout=20, text=True).strip()


@contextmanager
def serve(command, env, health):
    # Never upload process logs containing session or database data.
    with subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL) as process:
        try:
            for _ in range(90):
                if process.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(health, timeout=3) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(1)
            else:
                raise RuntimeError(f"Timed out waiting for {health}")
            if process.poll() is not None:
                raise RuntimeError(f"Process exited before {health} was ready")
            yield
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


def check_delivery(access, refresh):
    def ttl(container, key):
        return int(docker("exec", container, "redis-cli", "pttl", key))

    for _ in range(30):
        remaining = (access["exp"] - time.time()) * 1000
        values = [ttl(os.environ["CI_AUTH_REDIS"], "blacklist:token:" + access["jti"]),
                  ttl("gateway-redis-ci", "blacklist:" + access["jti"])]
        if all(0 < value and abs(value - remaining) < 3000 for value in values):
            break
        time.sleep(0.2)
    else:
        raise RuntimeError("Expected both stores to honor the access token expiration")
    if ttl("gateway-redis-ci", "blacklist:" + refresh["jti"]) != -2:
        raise RuntimeError("Gateway stored a refresh token ID")
    queues = docker("exec", os.environ["CI_BROKER"], "rabbitmqctl", "-q", "list_queues",
                    "name", "consumers", "messages_ready", "messages_unacknowledged")
    expected = ["gateway.token.blacklist.queue", "1", "0", "0"]
    if not any(line.split() == expected for line in queues.splitlines()):
        raise RuntimeError("Expected a live consumer and no pending deliveries")


def wait_for_health(url):
    for _ in range(60):
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except OSError:
            time.sleep(1)
    raise RuntimeError(f"Timed out waiting for {url}")


@contextmanager
def profiles(auth, user, project):
    postgres = os.environ["CI_POSTGRES"]
    kafka = "profile-kafka-ci"
    topic = "identity.created"

    def query(sql):
        return docker("exec", postgres, "psql", "-XAt", "-U", "ci", "-d", "ci", "-c", sql)

    def recover():
        time.sleep(8)  # Allow at least one failed delivery before making Kafka reachable.
        pending = set(query("SELECT event_id FROM identity_created_outbox").splitlines())
        if len(pending) != 2:
            raise RuntimeError("Expected two pending events")
        docker("run", "-d", "--rm", "--name", kafka, "-p", "127.0.0.1:9092:9092", "apache/kafka:3.9.0")
        return pending

    def records(tool, *args, data=None):
        return subprocess.run(
            ["docker", "exec", "-i", kafka, f"/opt/kafka/bin/kafka-console-{tool}.sh",
             "--bootstrap-server", "localhost:9092", "--topic", topic, *args],
            text=True, input=data, capture_output=True, timeout=60, check=True).stdout

    query("CREATE DATABASE profiles")
    query("CREATE DATABASE projects")
    subprocess.run(["docker", "pull", "apache/kafka:3.9.0"], check=True)
    subprocess.run(["docker", "build", "-t", "user-ci", "../user"], check=True)
    subprocess.run(["docker", "build", "-t", "project-ci", "../project"], check=True)
    docker("run", "-d", "--rm", "--name", "user-ci", "--network", "host",
           "-e", "ASPNETCORE_URLS=" + user, "-e", "Database__MigrateOnStartup=true",
           "-e", "ConnectionStrings__UserDb=Host=127.0.0.1;Database=profiles;Username=ci;Password=ci",
           "-e", "Jwt__Issuer=" + os.environ["JWT_ISSUER"],
           "-e", "Jwt__JwksUrl=" + auth + "/.well-known/jwks.json",
           "-e", "Jwt__RequireHttpsMetadata=false", "-e", "Kafka__BootstrapServers=127.0.0.1:9092",
           "user-ci")
    try:
        docker("run", "-d", "--rm", "--name", "project-ci", "--network", "host",
               "-e", "PORT=18084", "-e", "SERVER_ADDRESS=127.0.0.1",
               "-e", "DB_HOST", "-e", "DB_PORT", "-e", "DB_NAME=projects",
               "-e", "DB_USER", "-e", "DB_PASSWORD", "-e", "JWT_ISSUER", "-e", "JWT_JWKS_URL",
               "-e", "SPRING_PROFILES_ACTIVE=ci", "project-ci")
        wait_for_health(user + "/health")
        wait_for_health(project + "/actuator/health")
        yield recover, lambda: records("consumer", "--from-beginning", "--max-messages", "2",
                                       "--timeout-ms", "20000"), lambda data: records("producer", data=data)
        for _ in range(30):
            if query("SELECT count(*) FROM identity_created_outbox") == "0":
                break
            time.sleep(1)
        else:
            raise RuntimeError("Expected an empty outbox after delivery")
    finally:
        subprocess.run(["docker", "rm", "-f", "user-ci", "project-ci", kafka], timeout=30)


@contextmanager
def permission_stack():
    # Use the production Compose contract with a disposable bridge and a local Auth JVM.
    docker("network", "create", "kaditsm-network")
    env = dict(os.environ, POSTGRES_PASSWORD="ci-bootstrap", PERMISSION_PASSWORD="ci-permission",
               SPICE_PASSWORD="ci-spice", SPICE_TOKEN="ci-spicedb")
    del env["JWT_PRIVATE_KEY"]
    compose = ["docker", "compose", "-p", "permission", "-f", "../permission/docker-compose.yml", "-f", "-"]
    auth = "http://host.docker.internal:18080"
    override = json.dumps({"services": {"permission-service": {
        "extra_hosts": ["host.docker.internal:host-gateway"],
        "environment": {"Auth__BaseUrl": auth, "Jwt__JwksUrl": auth + "/.well-known/jwks.json"}
    }}})
    try:
        for build in (["--build"], []):
            subprocess.run([*compose, "up", "-d", *build, "--wait", "--wait-timeout", "180",
                            "permission-service"], input=override, text=True, env=env, check=True)
            verify("permission")
        yield "http://127.0.0.1:8085"
    finally:
        subprocess.run([*compose, "down", "-v"], input=override, text=True, env=env, timeout=90)


def main():
    if (os.getenv("RUNNER_ENVIRONMENT") != "github-hosted" or os.getenv("GITHUB_EVENT_NAME") != "pull_request"
            or os.getenv("DB_HOST") != "127.0.0.1" or os.getenv("DB_NAME") != "ci"):
        raise SystemExit("Expected a disposable hosted Auth check")
    auth = "http://127.0.0.1:18080"
    gateway = "http://127.0.0.1:18081"
    user = "http://127.0.0.1:18083"
    project = "http://127.0.0.1:18084"
    with tempfile.TemporaryDirectory() as tmp:
        binary = str(Path(tmp) / "gateway")
        subprocess.run(["go", "build", "-o", binary, "./cmd/gateway"], cwd="../gateway", check=True)
        routes = json.loads(Path("../gateway/routes.json").read_text())
        for route in routes:
            route["target_url"] = (route["target_url"].replace("http://auth-service:8080", auth)
                                  .replace("http://user-service:8080", user)
                                  .replace("http://project-service:8080", project))
        config = Path(tmp) / "routes.json"
        config.write_text(json.dumps(routes))
        env = dict(os.environ, PORT="18081", JWKS_URL=auth + "/.well-known/jwks.json",
                   ROUTES_FILE_PATH=str(config), REDIS_ADDR="127.0.0.1:6380",
                   RABBITMQ_USER="ci", RABBITMQ_PASS="ci")
        del env["JWT_PRIVATE_KEY"]
        docker("run", "-d", "--rm", "--name", "gateway-redis-ci", "-p", "127.0.0.1:6380:6379", "redis:7-alpine")
        try:
            jar, = Path("target").glob("*.jar")
            auth_env = dict(os.environ, PORT="18080", KAFKA_BOOTSTRAP_SERVERS="127.0.0.1:9092",
                            SPRING_MAIN_LAZY_INITIALIZATION="true")
            with serve(["java", "-jar", str(jar)], auth_env, auth + "/actuator/health"):
                with (serve([binary], env, gateway + "/health"), permission_stack() as permission,
                      profiles(auth, user, project) as callbacks):
                    check_profiles(gateway, *callbacks)
                    check_tenants(gateway, auth, user, project)
                    check_sessions(gateway, env["JWT_ISSUER"], check_delivery, permission=permission)
        finally:
            docker("rm", "-f", "gateway-redis-ci")


if __name__ == "__main__":
    main()
