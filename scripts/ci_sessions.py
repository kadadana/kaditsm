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


def main():
    if (os.getenv("RUNNER_ENVIRONMENT") != "github-hosted" or os.getenv("GITHUB_EVENT_NAME") != "pull_request"
            or os.getenv("DB_HOST") != "127.0.0.1" or os.getenv("DB_NAME") != "ci"):
        raise SystemExit("Expected a disposable hosted Auth check")
    auth = "http://127.0.0.1:18080"
    gateway = "http://127.0.0.1:18081"
    with tempfile.TemporaryDirectory() as tmp:
        binary = str(Path(tmp) / "gateway")
        subprocess.run(["go", "build", "-o", binary, "./cmd/gateway"], cwd="../gateway", check=True)
        routes = json.loads(Path("../gateway/routes.json").read_text())
        route = next(r for r in routes if r["path_prefix"] == "/api/v1/auth")
        route["target_url"] = auth
        config = Path(tmp) / "routes.json"
        config.write_text(json.dumps([route]))
        env = dict(os.environ, PORT="18081", JWKS_URL=auth + "/.well-known/jwks.json",
                   ROUTES_FILE_PATH=str(config), REDIS_ADDR="127.0.0.1:6380",
                   RABBITMQ_USER="ci", RABBITMQ_PASS="ci")
        del env["JWT_PRIVATE_KEY"]
        docker("run", "-d", "--rm", "--name", "gateway-redis-ci", "-p", "127.0.0.1:6380:6379", "redis:7-alpine")
        try:
            jar, = Path("target").glob("*.jar")
            with serve(["java", "-jar", str(jar)], dict(os.environ, PORT="18080"), auth + "/actuator/health"):
                with serve([binary], env, gateway + "/health"):
                    check_sessions(gateway, env["JWT_ISSUER"], check_delivery)
        finally:
            docker("rm", "-f", "gateway-redis-ci")


if __name__ == "__main__":
    main()
