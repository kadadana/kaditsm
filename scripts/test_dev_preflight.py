"""Run with python3 -B -m unittest discover -s scripts from the repository root."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import dev_preflight as dev


ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docker-compose.infra.yml"
NETWORK = "dev-kaditsm_default"
VOLUME = "dev-kaditsm_data"
PORT = 5431


def container(service="postgres", state="exited", project=dev.PROJECT):
    labels = {
        dev.LABEL + "project": project,
        dev.LABEL + "service": service,
        dev.LABEL + "project.working_dir": str(ROOT),
        dev.LABEL + "project.config_files": str(FILE),
    }
    return {
        "Name": f"/{project}-{service}", "Config.Labels": labels, "State.Status": state,
        "HostConfig.PortBindings": {"5432/tcp": [{"HostPort": str(PORT)}]},
        "NetworkSettings.Networks": {NETWORK: {}},
        "Mounts": [
            {"Type": "volume", "Name": VOLUME, "Destination": "/data"},
            {"Type": "bind", "Source": str(ROOT / "init-db.sh"), "RW": False,
             "Destination": "/docker-entrypoint-initdb.d/init-db.sh"},
        ],
    }


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.services = {name: {"networks": {"default": {}}} for name in dev.MEMORY}
        for service, (source, target) in dev.BIND_INPUTS.items():
            self.services[service]["volumes"] = [
                {"type": "bind", "source": str(ROOT / source), "target": target, "read_only": True}
            ]
        pg = self.services["postgres"]
        pg["container_name"] = "dev-kaditsm-postgres"
        pg["ports"] = [{"published": str(PORT), "protocol": "tcp"}]
        pg["volumes"].append({"type": "volume", "source": "data", "target": "/data"})
        self.config = {
            "name": dev.PROJECT, "services": self.services,
            "networks": {"default": {"name": NETWORK}}, "volumes": {"data": {"name": VOLUME}},
        }
        self.rows = [container()]
        self.listeners = ""
        self.memory = 4096
        self.disk = 8192
        self.labels = {
            "volume": {dev.LABEL + "project": dev.PROJECT, dev.LABEL + "volume": "data"},
            "network": {dev.LABEL + "project": dev.PROJECT, dev.LABEL + "network": "default"},
        }

    def command(self, args, **kwargs):
        # Allow only the read operations exercised by a full preflight.
        self.assertNotIn("up", args)
        match args:
            case ("docker", "context", "show"):
                result = "default"
            case ("docker", "info", "--format", "{{.ID}}"):
                result = "trusted"
            case ("docker", "info", "--format", "{{.DockerRootDir}}"):
                result = "docker-data"
            case ("docker", "compose", "-f", path, "config", "--format", "json"):
                self.assertEqual(path, str(FILE))
                result = json.dumps(self.config)
            case ("docker", "network" | "volume" as kind, "ls", *_):
                result = NETWORK if kind == "network" else VOLUME
            case ("docker", "network" | "volume" as kind, "inspect", *_):
                result = json.dumps(self.labels[kind])
            case ("docker", "ps", "--all", "--quiet", "--no-trunc"):
                result = "id" if self.rows else ""
            case ("docker", "container", "inspect", "--format", _, "id"):
                result = "\n".join("\t".join(map(json.dumps, row.values())) for row in self.rows)
            case ("ss", "-H", "-lnt"):
                result = self.listeners
            case _:
                self.fail(f"Unexpected operation {args[:3]}")
        return CompletedProcess(args, 0, result, "")

    def run_check(self, expected=1, engine="trusted", file=FILE):
        output = StringIO()
        real_read = Path.read_text

        def read_text(path, **kwargs):
            if path == Path("/proc/meminfo"):
                return f"MemAvailable: {self.memory * 1024} kB"
            return real_read(path, **kwargs)

        with (
            patch("sys.argv", ["dev_preflight.py", "-f", str(file), "postgres"]),
            patch.dict("os.environ", {"KADITSM_DOCKER_ID": engine}, clear=True),
            patch("subprocess.run", side_effect=self.command),
            patch("shutil.disk_usage", return_value=SimpleNamespace(free=self.disk * 1024**2)),
            patch.object(Path, "read_text", read_text),
            redirect_stdout(output), redirect_stderr(output),
        ):
            result = dev.main()
        self.assertEqual(result, expected, output.getvalue())
        self.assertNotIn(str(ROOT), output.getvalue())
        self.assertNotIn("sensitive", output.getvalue())
        return output.getvalue()

    def test_stopped_and_absent_services(self):
        self.assertIn("postgres: exited", self.run_check(0))
        self.rows.clear()
        self.assertIn("postgres: absent", self.run_check(0))

    def test_running_owner_does_not_conflict_or_count_twice(self):
        self.rows = [container(state="running")]
        self.listeners = f"LISTEN 0 10 *:{PORT} *:*"
        self.memory = 1024
        self.assertIn("PASS", self.run_check(0))

    def test_reject_production_include_and_wrong_target_or_project(self):
        self.assertIn("infrastructure file", self.run_check(file=ROOT / "docker-compose.yml"))
        self.assertIn("engine ID mismatch", self.run_check(engine="other"))
        self.config["name"] = "sensitive"
        self.assertIn("Unexpected project", self.run_check())

    def test_missing_input_or_dynamic_port(self):
        mount = self.services["postgres"]["volumes"][0]
        mount["source"] = str(ROOT / "missing")
        self.assertIn("init-db.sh", self.run_check())
        mount["source"] = str(ROOT / "init-db.sh")
        del self.services["postgres"]["ports"][0]["published"]
        self.assertIn("fixed TCP", self.run_check())

    def test_compose_diagnostics_are_private(self):
        with patch("subprocess.run", return_value=CompletedProcess([], 1, "sensitive", "sensitive")):
            with self.assertRaisesRegex(dev.Blocked, "^Check the dev Compose") as error:
                dev.load_config(FILE)
        self.assertNotIn("sensitive", str(error.exception))

    def test_foreign_port_and_host_listener(self):
        self.listeners = f"LISTEN 0 10 [::]:{PORT} [::]:*"
        self.assertIn("already listening", self.run_check())
        self.listeners = ""
        foreign = container(project="sensitive")
        foreign["Mounts"] = []
        foreign["NetworkSettings.Networks"] = {}
        self.rows.append(foreign)
        self.assertIn("another container", self.run_check())

    def test_ownership_and_attachment_conflicts(self):
        for kind in self.labels:
            with self.subTest(kind=kind), patch.dict(self.labels[kind], {dev.LABEL + "project": "other"}):
                self.assertIn("conflicting ownership", self.run_check())
        self.rows.append(container(project="sensitive"))
        self.assertIn("foreign container", self.run_check())
        self.rows.pop()
        self.rows[0]["Mounts"][0]["Destination"] = "/unexpected"
        self.assertIn("volume mapping", self.run_check())

    def test_capacity_blocks_both_shortages(self):
        self.memory, self.disk = 100, 100
        result = self.run_check()
        self.assertIn("Insufficient RAM", result)
        self.assertIn("Insufficient Docker disk", result)

    def test_existing_bind_must_stay_read_only(self):
        self.rows[0]["Mounts"][1]["RW"] = True
        self.assertIn("existing bind mounts", self.run_check())

    def test_dependency_closure_and_duplicate_ports(self):
        self.services["spicedb"]["depends_on"] = {"postgres": {}}
        self.services["spicedb"]["ports"] = self.services["postgres"]["ports"]
        selected = dev.selected_services(self.services, ["spicedb"])
        self.assertEqual(selected, {"postgres", "spicedb"})
        self.assertIn("duplicated", next(dev.port_issues(self.services, selected, {}, set())))
        with self.assertRaises(dev.Blocked):
            dev.selected_services(self.services, ["unknown"])
