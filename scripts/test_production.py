import json
import os
import unittest
from unittest.mock import call, patch

import production


class ProductionChecks(unittest.TestCase):
    @patch("production.docker")
    def test_permission_allows_only_loopback_rest(self, docker):
        prefix = "permission permission-service healthy sha256:1 "
        rest = [{"HostIp": "127.0.0.1", "HostPort": "8085"}]
        docker.return_value = prefix + json.dumps({"8085/tcp": rest, "9085/tcp": None})
        self.assertEqual(production.inspect_app("permission"), ("sha256:1", 8085))
        for ports in [{}, {"8085/tcp": rest, "9085/tcp": rest},
                      {"8085/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8085"}]}]:
            docker.return_value = prefix + json.dumps(ports)
            with self.assertRaises(ValueError):
                production.inspect_app("permission")

    @patch("production.docker")
    def test_only_accepts_the_expected_healthy_compose_app(self, docker):
        ports = json.dumps({"8082/tcp": [{"HostIp": "0.0.0.0", "HostPort": "18082"}]})
        docker.return_value = f"tenant tenant-service healthy sha256:1 {ports}"
        self.assertEqual(production.inspect_app("tenant"), ("sha256:1", 18082))
        for metadata in ("dev tenant-service healthy", "tenant other healthy",
                         "tenant tenant-service unhealthy"):
            with self.subTest(metadata=metadata), self.assertRaises(ValueError):
                docker.return_value = f"{metadata} sha256:1 {ports}"
                production.inspect_app("tenant")

    @patch("production.http.client.HTTPConnection")
    def test_no_redirects_or_unexpected_success_on_protected_routes(self, connection):
        response = connection.return_value.getresponse.return_value
        for status in (200, 302, 500):
            response.status = status
            with self.assertRaises(ValueError):
                production.probe(8080, "/users/me", 401)
        response.status = 401
        production.probe(8080, "/users/me", 401)
        self.assertEqual(connection.return_value.close.call_count, 4)

    @patch("production.http.client.HTTPConnection")
    def test_auth_requires_an_rsa_key(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        for body in (b"invalid", b"[]", b'{"keys":[]}', b'{"keys":[{"kty":"EC"}]}'):
            response.read.return_value = body
            with self.assertRaises(ValueError):
                production.probe(8080, "/.well-known/jwks.json", 200)
        response.read.return_value = b'{"keys":[{"kty":"RSA"}]}'
        production.probe(8080, "/.well-known/jwks.json", 200)

    @patch("production.verify", side_effect=[ValueError("unhealthy")] + ["id"] * (len(production.PROBES) - 1))
    @patch("sys.argv", ["production.py", "check"])
    @patch("sys.stderr")
    def test_monitor_reports_failure_and_continues(self, stderr, verify):
        self.assertEqual(production.main(), 1)
        self.assertEqual(verify.call_args_list, [call(app) for app in production.PROBES])

    @patch("production.release")
    @patch("sys.stderr")
    def test_rejects_release_from_a_pr_or_non_main_ref(self, stderr, release):
        for event, ref in [("pull_request", "refs/heads/main"), ("push", "refs/heads/topic")]:
            with patch.dict(os.environ, GITHUB_EVENT_NAME=event, GITHUB_REF=ref,
                            RUNNER_ENVIRONMENT="self-hosted"), \
                    patch("sys.argv", ["production.py", "deploy", "tenant"]), self.assertRaises(SystemExit):
                production.main()
        release.assert_not_called()

    @patch("production.subprocess.run")
    @patch("production.docker")
    @patch("production.verify", side_effect=[ValueError("unhealthy"), "new"])
    def test_retry_does_not_overwrite_the_saved_image(self, verify, docker, run):
        production.release("auth")
        docker.assert_not_called()
        self.assertIn("--build", run.call_args.args[0])
        self.assertEqual(verify.call_count, 2)

    @patch("production.subprocess.run")
    @patch("production.docker", return_value="saved")
    @patch("production.verify", return_value="wrong")
    def test_rollback_requires_the_saved_image_and_checks_the_result(self, verify, docker, run):
        for requested in ("", "unknown"):
            with self.assertRaises(ValueError):
                production.release("user", requested)
        run.assert_not_called()
        with self.assertRaisesRegex(ValueError, "running image"):
            production.release("user", "saved")
        command = run.call_args.args[0]
        self.assertIn("--no-deps", command)
        self.assertIn("--no-build", command)
        self.assertEqual(command[command.index("--pull") + 1], "never")
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), {
            "services": {"user-service": {"image": "kaditsm-rollback/user:previous"}}
        })
