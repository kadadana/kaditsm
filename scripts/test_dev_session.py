import unittest
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from unittest.mock import patch

import dev_session as dev
from dev_session import plan as real_plan
import dev_smoke
from package_dev import package


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.path = Path("/dev/docker-compose.yml")
        for target in ("preflight.check", "preflight.load_config", "read", "plan", "inspect",
                       "wait_ready", "exclusive"):
            mock = patch("dev_session." + target).start()
            setattr(self, target.split(".")[-1], mock)
        self.addCleanup(patch.stopall)
        self.load_config.return_value = {"services": {"postgres": {}, "redis": {}}}
        self.plan.return_value = {"postgres": "pg-id", "redis": "redis-id"}
        self.inspect.return_value = {"State": {"Running": False}}

    def commands(self):
        return [(c.args[1], c.args[-1]) for c in self.read.call_args_list]

    def session(self):
        return dev.session(self.path, ["postgres", "redis"])

    def test_existing_service_is_preserved(self):
        self.inspect.side_effect = [{"State": {"Running": True}}, {"State": {"Running": False}}]
        with self.session():
            self.assertEqual(self.commands(), [("start", "redis-id")])
        self.assertEqual(self.commands(), [("start", "redis-id"), ("stop", "redis-id")])

    def test_preflight_failure_prevents_start(self):
        self.check.side_effect = dev.Blocked("wrong target")
        with self.assertRaises(dev.Blocked), self.session():
            self.fail()
        self.read.assert_not_called()

    def test_failed_probe_releases_only_started_containers_in_reverse_order(self):
        self.wait_ready.side_effect = [None, dev.Blocked("probe failed")]
        with self.assertRaises(dev.Blocked), self.session():
            self.fail()
        self.assertEqual(self.commands(), [
            ("start", "pg-id"), ("start", "redis-id"), ("stop", "redis-id"), ("stop", "pg-id")])

    def test_cleanup_continues_after_a_stop_failure(self):
        self.read.side_effect = ["ok", "ok", dev.Blocked("failure"), "ok"]
        with self.assertRaisesRegex(dev.Blocked, "cleanup for redis"), self.session():
            pass
        self.assertEqual(self.commands()[-1], ("stop", "pg-id"))

    def test_migrations_are_not_entry_points(self):
        with self.assertRaises(dev.Blocked), dev.session(self.path, ["spicedb-migrate"]):
            self.fail()
        self.read.assert_not_called()

    def test_wrong_ownership_blocks_before_start(self):
        self.inspect.return_value = {"Config": {"Labels": {}, "Env": []}, "HostConfig": {"PortBindings": {}}}
        with self.assertRaises(dev.Blocked):
            real_plan(self.path, {"postgres": {"container_name": "test"}}, {"postgres"})
        self.read.assert_not_called()

    def test_failed_application_is_removed_by_id(self):
        with (
            patch("dev_smoke.options", return_value=({}, ["image"])),
            patch("dev_smoke.subprocess.run") as process,
            patch("dev_smoke.inspect", return_value={"State": {"Running": False}}),
            patch("dev_smoke.read") as read,
        ):
            process.return_value.stdout = "app-id"
            process.return_value.stderr = ""
            with self.assertRaisesRegex(dev.Blocked, "failed its dev health"):
                dev_smoke.smoke("gateway", {}, self.path.parent)
            read.assert_called_once_with("docker", "rm", "-f", "app-id")

    def test_application_memory_is_reserved_before_start(self):
        with dev.session(self.path, ["postgres"], dev_smoke.MEMORY_MIB["project"]):
            self.check.assert_called_once_with(self.path, ["postgres"], 768)

    def test_session_releases_dependencies_on_interruption(self):
        with self.assertRaises(KeyboardInterrupt), self.session():
            raise KeyboardInterrupt
        self.assertEqual(self.commands()[-2:], [("stop", "redis-id"), ("stop", "pg-id")])


class ArchiveTests(unittest.TestCase):
    def test_exclude_local_inputs_and_make_gateway_executable(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "build"
            gateway = folder / "gateway"
            gateway.mkdir(parents=True)
            for filename in (".env", "appsettings.json", "gateway", "routes.json", "private.pem"):
                (gateway / filename).touch()
            dest = Path(tmp) / "dev.tar.gz"
            package(folder, dest)
            with tarfile.open(dest) as archive:
                self.assertEqual(archive.getnames(), ["gateway/gateway", "gateway/routes.json"])
                self.assertEqual(archive.getmember("gateway/gateway").mode, 0o755)
