"""Start an isolated PostgreSQL 17 cluster for ClearKit verification.

No machine-wide server, default database, or default password is reused.
The password is generated per cluster and stored only in the ignored .local dir.

Usage:
    python scripts/dev_pg.py start|status|stop
Prerequisite: PostgreSQL 17 binaries on PATH, or PG_BIN set to their bin dir.
"""
from __future__ import annotations

import argparse
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
PGDATA = LOCAL / "pgdata"
PWFILE = LOCAL / "pg_password.txt"
PORTFILE = LOCAL / "pg_port.txt"
DSNFILE = LOCAL / "pg_dsn.txt"
LOGFILE = LOCAL / "postgres.log"
USER = "clearkit"
DATABASE = "clearkit_test"
DEFAULT_PORT = 5433
FALLBACK_START = 55433


def binary(name: str) -> str:
    exe = name + (".exe" if os.name == "nt" else "")
    candidates: list[Path] = []
    pg_bin = os.environ.get("PG_BIN")
    if pg_bin:
        candidates.append(Path(pg_bin) / exe)
    from_path = shutil.which(exe)
    if from_path:
        candidates.append(Path(from_path))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    raise SystemExit(f"cannot find {exe}; set PG_BIN to PostgreSQL 17 bin directory")


def run(args: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def read_password() -> str:
    if not PWFILE.is_file():
        LOCAL.mkdir(parents=True, exist_ok=True)
        PWFILE.write_text(secrets.token_urlsafe(24) + "\n", encoding="utf-8")
    return PWFILE.read_text(encoding="utf-8").strip()


def port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.15)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def read_port() -> int:
    if PORTFILE.is_file():
        try:
            return int(PORTFILE.read_text(encoding="utf-8").strip())
        except ValueError:
            pass
    requested = int(os.environ.get("CLEARKIT_PG_PORT", DEFAULT_PORT))
    port = requested
    if not port_available(port):
        port = FALLBACK_START
        while not port_available(port):
            port += 1
    PORTFILE.write_text(str(port) + "\n", encoding="utf-8")
    return port


def pg_env(password: str) -> dict[str, str]:
    env = dict(os.environ)
    env["PGPASSWORD"] = password
    return env


def ready(port: int) -> bool:
    result = run([binary("pg_isready"), "-h", "127.0.0.1", "-p", str(port)])
    return result.returncode == 0


def init_cluster() -> None:
    if (PGDATA / "PG_VERSION").is_file():
        return
    LOCAL.mkdir(parents=True, exist_ok=True)
    read_password()
    result = run(
        [
            binary("initdb"),
            "-D",
            str(PGDATA),
            "-U",
            USER,
            "--auth=scram-sha-256",
            "--pwfile",
            str(PWFILE),
            "--encoding=UTF8",
            "--no-locale",
        ]
    )
    if result.returncode != 0:
        raise SystemExit("initdb failed:\n" + result.stdout + result.stderr)


def launch(port: int) -> None:
    log_handle = open(LOGFILE, "ab")
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": log_handle,
        "stderr": subprocess.STDOUT,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    process = subprocess.Popen(
        [binary("postgres"), "-D", str(PGDATA), "-p", str(port), "-h", "127.0.0.1"],
        **kwargs,
    )
    log_handle.close()
    deadline = time.time() + 30
    while time.time() < deadline:
        if ready(port):
            return
        if process.poll() is not None:
            break
        time.sleep(0.25)
    tail = ""
    if LOGFILE.is_file():
        tail = "\n".join(LOGFILE.read_text(encoding="utf-8", errors="replace").splitlines()[-20:])
    raise SystemExit(f"PostgreSQL did not become ready on 127.0.0.1:{port}\n{tail}")


def ensure_database(port: int, password: str) -> None:
    env = pg_env(password)
    exists = run(
        [
            binary("psql"),
            "-h",
            "127.0.0.1",
            "-p",
            str(port),
            "-U",
            USER,
            "-d",
            "postgres",
            "-tAc",
            f"SELECT 1 FROM pg_database WHERE datname = '{DATABASE}'",
        ],
        env=env,
    )
    if exists.returncode != 0:
        raise SystemExit("cannot connect to the isolated PostgreSQL:\n" + exists.stderr)
    if exists.stdout.strip() != "1":
        created = run(
            [binary("createdb"), "-h", "127.0.0.1", "-p", str(port), "-U", USER, DATABASE],
            env=env,
        )
        if created.returncode != 0:
            raise SystemExit("createdb failed:\n" + created.stderr)


def start() -> int:
    LOCAL.mkdir(parents=True, exist_ok=True)
    password = read_password()
    port = read_port()
    init_cluster()
    if not ready(port):
        launch(port)
    ensure_database(port, password)
    quoted = urllib.parse.quote(password, safe="")
    dsn = f"postgresql+asyncpg://{USER}:{quoted}@127.0.0.1:{port}/{DATABASE}"
    DSNFILE.write_text(dsn + "\n", encoding="utf-8")
    print(f"PostgreSQL ready at 127.0.0.1:{port}; DSN written to .local/pg_dsn.txt")
    return 0


def stop() -> int:
    if not (PGDATA / "PG_VERSION").is_file():
        print("No isolated cluster initialized under .local/pgdata")
        return 0
    result = run([binary("pg_ctl"), "-D", str(PGDATA), "stop", "-m", "fast"])
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    return result.returncode


def status() -> int:
    if not (PGDATA / "PG_VERSION").is_file():
        print("not initialized")
        return 1
    port = read_port()
    print(f"127.0.0.1:{port} is {'ready' if ready(port) else 'not ready'}")
    return 0 if ready(port) else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["start", "stop", "status"])
    args = parser.parse_args()
    if args.command == "start":
        return start()
    if args.command == "stop":
        return stop()
    return status()


if __name__ == "__main__":
    sys.exit(main())
