"""Windows development commands. Run from the repository root with Python 3.12+."""
import argparse
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
DEPS = Path(os.environ["LOCALAPPDATA"]) / "Shakir" / "DataQualityPlatform"
PYTHON = DEPS / "python/Scripts/python.exe"
DB_ENV = DEPS / "db.env"
WEB = DEPS / "frontend"
SOURCE = ROOT / "frontend"
BACKEND = ROOT / "backend"
STOP = DEPS / "stop.request"
BASE = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", POLARS_MAX_THREADS="2",
            OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")


def run(*args, cwd=ROOT, env=BASE, capture=False):
    return subprocess.run(args, cwd=cwd, env=env, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def compose(*args):
    host = run("docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}",
               capture=True).strip()
    if BASE.get("DOCKER_HOST") or host != "npipe:////./pipe/dockerDesktopLinuxEngine":
        raise SystemExit("Select the local Docker Desktop Linux context first.")
    if not DB_ENV.exists():
        if args[0] != "up":
            raise SystemExit("Missing private db.env. Run the db command first.")
        if run("docker", "volume", "ls", "--filter", "name=^dataqualityplatform_database$",
               "-q", capture=True).strip():
            raise SystemExit("Existing volume found. Restore its private db.env before starting.")
        with DB_ENV.open("x", encoding="ascii") as stream:
            stream.write(f"POSTGRES_PASSWORD={secrets.token_hex(32)}\n")
    env = {key: value for key, value in BASE.items()
           if key != "POSTGRES_PASSWORD" and not key.startswith("COMPOSE_")}
    run("docker", "compose", "--env-file", DB_ENV, "-f", "compose.yaml",
        "-p", "dataqualityplatform", *args, env=env)


def backend_env():
    key, sep, value = DB_ENV.read_text(encoding="ascii").strip().partition("=")
    if key != "POSTGRES_PASSWORD" or not sep or not value:
        raise SystemExit("Invalid private db.env")
    return dict(BASE, POSTGRES_PASSWORD=value, DQP_MODE="local",
                DQP_DB_NAME="dataquality", DQP_DB_USER="dataquality",
                DQP_ORIGIN="http://127.0.0.1:5173", DQP_DB_HOST="127.0.0.1", DQP_DB_PORT="45432")


def database():
    compose("up", "--wait", "--wait-timeout", "90", "--pull", "missing", "db")


def migrate():
    run(PYTHON, "-m", "alembic", "upgrade", "head", cwd=BACKEND, env=backend_env())


def inputs(root):
    allowed = {"src", "public", "tests", "index.html", "package.json", "package-lock.json",
               "vite.config.ts", "tsconfig.json", "check-source.mjs"}
    for directory, folders, files in root.walk():
        folders[:] = [d for d in folders if d not in {"node_modules", "dist", ".vite", "coverage"}]
        for name in folders + files:
            path = directory / name
            rel = path.relative_to(root)
            if (rel.parts[0] not in allowed or name.startswith(".") or path.is_symlink()
                    or path.is_junction() or name.endswith((".env", ".key", ".pem"))):
                raise SystemExit("Review unsupported frontend input: " + str(rel))
        for name in files:
            yield (directory / name).relative_to(root)


def sync_web():
    """Refresh edits and additions. Stop on removals instead of serving stale files."""
    source, mirror = set(inputs(SOURCE)), set(inputs(WEB))
    if mirror - source:
        raise SystemExit("Review obsolete private frontend inputs: " +
                         ", ".join(map(str, sorted(mirror - source))))
    if (WEB / "package-lock.json").read_bytes() != (SOURCE / "package-lock.json").read_bytes():
        raise SystemExit("Dependency lock changed. Refresh the private dependencies first.")
    for rel in source:
        target = WEB / rel
        if not target.exists() or target.read_bytes() != (SOURCE / rel).read_bytes():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / rel, target)


def web_checks():
    sync_web()
    for task in ("typecheck", "test", "build"):
        run("npm.cmd", "--prefix", WEB, "run", task)


def start_worker():
    return subprocess.Popen([PYTHON, "-m", "app.worker"], cwd=BACKEND, env=backend_env())


def serve():
    sync_web()
    run("node", WEB / "check-source.mjs")
    stop_before = STOP.read_bytes() if STOP.exists() else None
    children = []
    try:
        children.append(start_worker())
        restarts = 0
        api_env = backend_env()
        beans = DEPS / "bench-v2" / "beans.zip"
        if beans.is_file():
            api_env["DQP_BEAN_ARCHIVE"] = str(beans)
        children.append(subprocess.Popen(
            [PYTHON, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
             "--port", "8000", "--no-access-log", "--no-proxy-headers"],
            cwd=BACKEND, env=api_env))
        children.append(subprocess.Popen(
            ["node", WEB / "node_modules/vite/bin/vite.js"], cwd=WEB, env=BASE))
        while all(proc.poll() is None for proc in children[1:]):
            if STOP.exists() and STOP.read_bytes() != stop_before:
                return
            if children[0].poll() is not None and restarts < 3:
                restarts += 1
                print(f"Restarting the local worker ({restarts}/3).", flush=True)
                children[0] = start_worker()
            elif children[0].poll() is not None and restarts == 3:
                print("Worker unavailable. Fix the error and restart the launcher.", flush=True)
                restarts += 1
            time.sleep(1)
            sync_web()
        raise SystemExit("A server stopped unexpectedly. Check the messages above.")
    except KeyboardInterrupt:
        pass
    finally:
        for proc in children:
            if proc.poll() is None:
                proc.terminate()
            proc.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["db", "migrate", "start", "stop", "test", "web",
                                           "api-test", "benchmark", "recovery-demo"])
    action = parser.parse_args().action
    if not PYTHON.exists() or not (WEB / "node_modules").is_dir():
        raise SystemExit("Missing private dependencies. See README.md.")
    if action == "stop":
        STOP.write_bytes(secrets.token_bytes(16))
        time.sleep(2)
        compose("stop", "db")
    if action in ("db", "start", "test"):
        database()
    if action in ("migrate", "start"):
        migrate()
    if action == "start":
        serve()
    if action in ("api-test", "test"):
        run(PYTHON, "-m", "pytest", "-q", "-p", "no:cacheprovider", cwd=BACKEND, env=backend_env())
    if action in ("web", "test"):
        web_checks()
    if action == "benchmark":
        run(PYTHON, "-B", "check_recovery.py", cwd=BACKEND, env=backend_env())
    if action == "recovery-demo":
        sync_web()
        run("npm.cmd", "--prefix", WEB, "run", "build")
        run(PYTHON, "-B", "check_restart.py", "--demo", WEB, cwd=BACKEND, env=backend_env())


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
