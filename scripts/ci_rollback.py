"""Exercise the real Compose commands on a disposable GitHub-hosted runner."""

import os
import subprocess
import tempfile
from pathlib import Path

import production


def main():
    if (os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.getenv("GITHUB_EVENT_NAME") != "pull_request"):
        raise SystemExit("Expected a disposable hosted PR runner")

    app = "rollback-test"
    production.PROBES[app] = ("/health", "/missing", 404)
    with tempfile.TemporaryDirectory() as root:
        production.API = Path(root)
        directory = production.API / app
        directory.mkdir()
        (directory / "docker-compose.yml").write_text("""
services:
  rollback-test-service:
    build: .
    container_name: rollback-test-service
    ports: ["127.0.0.1::8080"]
    depends_on: [dependency]
    healthcheck:
      test: ["CMD", "wget", "-qO-", "http://127.0.0.1:8080/health"]
      interval: 1s
      timeout: 2s
      retries: 10
  dependency:
    image: busybox:1.37
    command: ["sleep", "600"]
    container_name: rollback-test-dependency
""")
        (directory / "Dockerfile").write_text("""
FROM busybox:1.37
COPY health /www/health
CMD ["httpd", "-f", "-p", "8080", "-h", "/www"]
""")
        try:
            marker = directory / "health"
            marker.write_text("first")
            production.release(app)
            first = production.verify(app)
            marker.write_text("second")
            production.release(app)
            if production.verify(app) == first:
                raise SystemExit("Expected the second image to replace the first")
            inspect = ("inspect", "--format", "{{.Id}} {{.State.StartedAt}}", "rollback-test-dependency")
            before = production.docker(*inspect)
            production.release(app, first)
            if before != production.docker(*inspect):
                raise SystemExit("Rollback disturbed the dependency")
        finally:
            subprocess.run(["docker", "compose", "-p", app, "down"], cwd=directory, check=True)


if __name__ == "__main__":
    main()
