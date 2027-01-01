"""Run one short-lived application at a time with its dev dependencies."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.request

from dev_preflight import load_config
from dev_session import Blocked, PROJECT, address, inspect, read, run, session

DEPENDENCIES = {
    "auth": ["postgres", "redis2", "rabbitmq"],
    "gateway": ["redis", "rabbitmq"],
    "tenant": ["postgres", "rabbitmq"],
    "project": ["postgres"],
    "permission": ["spicedb"],
    "user": ["postgres", "kafka"],
}
DOTNET = {"tenant": ("TenantService", "Postgres"), "user": ("UserService.Api", "UserDb"),
          "permission": ("PermissionService.Host", "Permission")}
MEMORY_MIB = {"auth": 768, "project": 768, "gateway": 128, **dict.fromkeys(DOTNET, 512)}


def settings(cid):
    return dict(item.split("=", 1) for item in inspect(cid)["Config"]["Env"])


def database(name, cid):
    if name == "project":
        if not os.getenv("PROJECT_DB_PASSWORD"):
            raise Blocked("Provide the existing dev PROJECT_DB_PASSWORD.")
        return "project_db", "project_user", os.environ["PROJECT_DB_PASSWORD"]
    pg = settings(cid)
    return tuple(pg[f"{name.upper()}_DB_{key}"] for key in ("NAME", "USER", "PASSWORD"))


def options(name, ids):
    env = {"PORT": "8080", "JWT_ISSUER": "kaditsm-dev"}
    # Only startup is tested. Do not route token traffic to a live issuer.
    jwks = "http://127.0.0.1:18080/.well-known/jwks.json"
    if name != "gateway":
        db, user, password = database(name, ids["postgres"])
        host = address(inspect(ids["postgres"]))
    if "rabbitmq" in ids:
        mq = settings(ids["rabbitmq"])
        broker = address(inspect(ids["rabbitmq"]))
        login, secret = mq["RABBITMQ_DEFAULT_USER"], mq["RABBITMQ_DEFAULT_PASS"]
    if name == "gateway":
        env.update(REDIS_ADDR=address(inspect(ids["redis"])) + ":6379", JWKS_URL=jwks,
                   RABBITMQ_HOST=broker, RABBITMQ_USER=login, RABBITMQ_PASS=secret)
        return env, ["alpine:3.23", "./gateway"]
    if name in DOTNET:
        assembly, connection = DOTNET[name]
        env.update(ASPNETCORE_ENVIRONMENT="Development", ASPNETCORE_URLS="http://+:8080",
                   DOTNET_gcServer="0", Jwt__Issuer=env["JWT_ISSUER"], Jwt__JwksUrl=jwks,
                   Jwt__RequireHttpsMetadata="false")
        def quote(value):
            return '"' + value.replace('"', '""') + '"'
        env["ConnectionStrings__" + connection] = (
            f"Host={host};Database={quote(db)};Username={quote(user)};Password={quote(password)}")
        if name == "permission":
            env.update(Ports__Rest="8080", Ports__Grpc="9085",
                       SpiceDb__Endpoint=address(inspect(ids["spicedb"])) + ":50051",
                       SpiceDb__Token=settings(ids["spicedb"])["SPICEDB_GRPC_PRESHARED_KEY"])
        elif name == "tenant":
            env.update(RabbitMq__HostName=broker, RabbitMq__UserName=login,
                       RabbitMq__Password=secret, RabbitMq__Port="5672", RabbitMq__Exchange="tenant.events")
        else:
            env.update(Kafka__BootstrapServers="kafka:19092", Kafka__GroupId="dev-health-check",
                       Kafka__IdentityTopic="dev.health.identity.created")
        return env, ["mcr.microsoft.com/dotnet/aspnet:10.0.16", "dotnet", assembly + ".dll"]

    env.update(DB_HOST=host, DB_PORT="5432", DB_NAME=db, DB_USER=user, DB_PASSWORD=password,
               SPRING_PROFILES_ACTIVE="dev", JWT_JWKS_URL=jwks, SPRING_JPA_OPEN_IN_VIEW="false",
               SPRING_MAIN_LAZY_INITIALIZATION="true")
    if name == "auth":
        key = read("openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
        env.update(JWT_PRIVATE_KEY=key, JWT_KEY_ID="smoke", REDIS_HOST=address(inspect(ids["redis2"])),
                   REDIS_PORT="6379", RABBITMQ_HOST=broker, RABBITMQ_PORT="5672",
                   RABBITMQ_USERNAME=login, RABBITMQ_PASSWORD=secret)
    version = 26 if name == "auth" else 21
    return env, [f"eclipse-temurin:{version}-jre-alpine", "java",
                         "-XX:MaxRAMPercentage=65.0", "-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1",
                         "-Xshare:auto", "-XX:+ExitOnOutOfMemoryError", "-jar", "app.jar"]


def smoke(name, ids, folder):
    env, cmd = options(name, ids)
    result = subprocess.run(
        ["docker", "run", "-d", "--pull=never", "--network", PROJECT + "_default",
         "--mount", f"type=bind,src={folder},dst=/app,readonly", "-w", "/app",
         "--memory", f"{MEMORY_MIB[name]}m", "--cpus", "1", "--log-driver", "local",
         *[arg for key in env for arg in ("-e", key)], *cmd],
        env={**os.environ, **env}, capture_output=True, text=True, check=True)
    cid = result.stdout.strip()
    try:
        spring = name in ("auth", "project")
        endpoint = "/actuator/health" if spring else "/health"
        http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(60):
            row = inspect(cid)
            if not row["State"]["Running"]:
                break
            url = "http://" + address(row) + ":8080" + endpoint
            try:
                with http.open(url, timeout=4) as response:
                    if response.status == 200 and (not spring or json.load(response)["status"] == "UP"):
                        print(f"PASS {name} {endpoint}", flush=True)
                        return
            except OSError:
                pass
            time.sleep(2)
        # Only report exception class names. Raw logs can contain dev credentials.
        logs = subprocess.run(["docker", "logs", "--tail", "150", cid],
                              capture_output=True, text=True, timeout=10)
        errors = re.findall(r"\b[A-Za-z]+(?:Exception|Error)\b", logs.stdout + logs.stderr)
        summary = ", ".join(sorted(set(errors))[:6]) or "no exception reported"
        raise Blocked(f"{name} failed its dev health check ({summary}).")
    finally:
        read("docker", "rm", "-f", cid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-f", "--file", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("services", nargs="+", choices=DEPENDENCIES)
    args = parser.parse_args()
    path = args.file.resolve()
    for name in args.services:
        with session(path, DEPENDENCIES[name], MEMORY_MIB[name]) as ids:
            if name == "project" and not os.getenv("PROJECT_DB_PASSWORD"):
                os.environ["PROJECT_DB_PASSWORD"] = load_config(path)["services"]["postgres"][
                    "environment"]["PROJECT_DB_PASSWORD"]
            smoke(name, ids, (args.artifacts / name).resolve(strict=True))


if __name__ == "__main__":
    run(main)
