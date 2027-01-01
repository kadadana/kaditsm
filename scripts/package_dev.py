"""Build development smoke-test artifacts for an x86-64 Linux VM."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "api/v1"
PROJECTS = {"tenant": "tenant/TenantService.csproj", "user": "user/UserService.Api",
            "permission": "permission/src/Host"}


def java(service, version, dest):
    home = Path(os.environ[f"JAVA_{version}_HOME"])
    wrapper = [str(API / service / "mvnw.cmd")] if os.name == "nt" else ["sh", "./mvnw"]
    subprocess.run([*wrapper, "-B", "-q", "package", "-DskipTests"], cwd=API / service,
                   env={**os.environ, "JAVA_HOME": str(home)}, check=True)
    jar, = (API / service / "target").glob("*.jar")
    dest.mkdir()
    shutil.copyfile(jar, dest / "app.jar")


def build(folder):
    java("auth", 26, folder / "auth")
    java("project", 21, folder / "project")
    gateway = folder / "gateway"
    gateway.mkdir()
    subprocess.run(["go", "build", "-o", str(gateway / "gateway"), "./cmd/gateway"],
                   cwd=API / "gateway", check=True,
                   env={**os.environ, "GOOS": "linux", "GOARCH": "amd64", "CGO_ENABLED": "0"})
    shutil.copyfile(API / "gateway/routes.json", gateway / "routes.json")
    targets = ROOT / "scripts/dev-runtime.targets"
    for service, project in PROJECTS.items():
        subprocess.run(["dotnet", "publish", str(API / project), "-c", "Release",
                        "-p:UseAppHost=false", f"-p:CustomAfterMicrosoftCommonTargets={targets}",
                        "-o", str(folder / service)], check=True)


def package(folder, dest):
    # Exclude configuration files, local dotenv files and debug output.
    with tarfile.open(dest, "x:gz", compresslevel=1) as archive:
        for file in sorted(folder.rglob("*")):
            if not file.is_file() or file.is_symlink():
                continue
            path = file.relative_to(folder).as_posix()
            if path not in ("gateway/gateway", "gateway/routes.json", "auth/app.jar", "project/app.jar"):
                if not path.endswith((".dll", ".so", ".deps.json", ".runtimeconfig.json")):
                    continue
            info = archive.gettarinfo(str(file), arcname=path)
            info.mode = 0o755 if path == "gateway/gateway" else 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            with file.open("rb") as stream:
                archive.addfile(info, stream)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    archive = parser.parse_args().archive.resolve()
    if archive.is_relative_to(ROOT) or archive.exists():
        parser.error("Choose a new archive outside the repository.")
    with TemporaryDirectory() as directory:
        build(Path(directory))
        package(Path(directory), archive)
