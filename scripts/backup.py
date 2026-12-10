"""Encrypted backups of the database, and restoring one (docs/runbook.md, D31).

    uv run python scripts/backup.py new-key
    uv run python scripts/backup.py backup <directory> [--keep 30]
    uv run python scripts/backup.py restore <file>

Settings come from the environment only, so that no password or key is typed into a command:

    BACKUP_DATABASE_URL    the database to copy (the owner's connection string)
    RESTORE_DATABASE_URL   the empty database to restore into
    BACKUP_KEY             the key from `new-key`; a backup cannot be read without it
    PG_DUMP, PG_RESTORE    the PostgreSQL programs, if they are not on the PATH

The names differ from DATABASE_URL on purpose, so that nothing is restored over the app's
database by mistake.
"""

import argparse
import os
import shlex
import subprocess
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from cryptography.fernet import Fernet, InvalidToken
from psycopg.conninfo import make_conninfo
from sqlalchemy import make_url
from sqlalchemy.exc import ArgumentError

PREFIX = "aero-"
SUFFIX = ".dump.enc"


class BackupError(Exception):
    """Something the person running the script can act on. Its message holds no secret."""


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise BackupError(f"Set {name}.")
    return value


def _cipher(env: Mapping[str, str]) -> Fernet:
    try:
        return Fernet(_required(env, "BACKUP_KEY"))
    except ValueError:
        raise BackupError("BACKUP_KEY is not a key made by `new-key`.") from None


def _connection(env: Mapping[str, str], name: str) -> dict[str, str]:
    """The connection string as PostgreSQL's own environment variables."""
    try:
        url = make_url(_required(env, name))
    except (ArgumentError, ValueError):
        raise BackupError(f"{name} is not a connection string.") from None
    parts = {
        "PGHOST": url.host,
        "PGPORT": str(url.port or 5432),
        "PGUSER": url.username,
        "PGPASSWORD": url.password,
        "PGDATABASE": url.database,
        "PGSSLMODE": url.query.get("sslmode"),
        "PGCHANNELBINDING": url.query.get("channel_binding"),
    }
    if not url.host or not url.database:
        raise BackupError(f"{name} must name a host and a database.")
    return {key: str(value) for key, value in parts.items() if value}


def _run(
    env: Mapping[str, str],
    program: str,
    arguments: list[str],
    database: dict[str, str],
    data: bytes,
) -> bytes:
    """Run pg_dump or pg_restore. The password travels in the environment, not in a command."""
    default = program.lower()
    command = shlex.split(env.get(program, default)) + arguments
    # The caller's own PG variables must not change which database is reached.
    clean = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    try:
        done = subprocess.run(command, input=data, capture_output=True, env=clean | database)
    except FileNotFoundError:
        raise BackupError(f"{default} was not found. Install it, or set {program}.") from None
    if done.returncode != 0:
        # The first line only: later lines can quote saved values.
        reason = done.stderr.decode(errors="replace").strip().splitlines()
        raise BackupError(f"{default} failed: {reason[0] if reason else 'no message'}")
    return done.stdout


def backup(directory: Path, env: Mapping[str, str], keep: int | None = None) -> Path:
    """Write one encrypted copy of the database into the directory and return its path."""
    if keep is not None and keep < 1:
        raise BackupError("--keep must be at least 1.")
    cipher = _cipher(env)
    database = _connection(env, "BACKUP_DATABASE_URL")
    # The copy stays in memory until it is encrypted: no readable file is ever written.
    arguments = ["--format=custom", "--no-owner", "--no-privileges"]
    dump = _run(env, "PG_DUMP", arguments, database, b"")

    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    path = directory / f"{PREFIX}{stamp}{SUFFIX}"
    partial = path.with_suffix(".partial")
    # Readable by its owner only, and never written over an existing file.
    with os.fdopen(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(cipher.encrypt(dump))
    try:
        os.link(partial, path)
    except FileExistsError:
        raise BackupError(f"{path.name} already exists.") from None
    finally:
        partial.unlink()

    if keep is not None:
        # The names begin with the time, so their order is their age.
        for old in sorted(directory.glob(f"{PREFIX}*{SUFFIX}"))[:-keep]:
            old.unlink()
    return path


def _is_empty(database: dict[str, str]) -> bool:
    names = {
        "PGHOST": "host",
        "PGPORT": "port",
        "PGUSER": "user",
        "PGPASSWORD": "password",
        "PGDATABASE": "dbname",
        "PGSSLMODE": "sslmode",
        "PGCHANNELBINDING": "channel_binding",
    }
    try:
        conninfo = make_conninfo(**{names[key]: value for key, value in database.items()})
        with psycopg.connect(conninfo) as opened:
            row = opened.execute(
                "SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace"
            ).fetchone()
    except psycopg.OperationalError:
        raise BackupError("Could not connect to the database to restore into.") from None
    return row is not None and row[0] == 0


def restore(path: Path, env: Mapping[str, str]) -> None:
    """Fill an empty database from a backup, all of it or nothing."""
    cipher = _cipher(env)
    database = _connection(env, "RESTORE_DATABASE_URL")
    try:
        dump = cipher.decrypt(path.read_bytes())
    except FileNotFoundError:
        raise BackupError(f"There is no file {path}.") from None
    except InvalidToken:
        raise BackupError("Wrong key, or the file is damaged. Nothing was restored.") from None
    if not _is_empty(database):
        raise BackupError("The database is not empty. Restore into a new one.")
    arguments = [
        "--no-owner",
        "--no-privileges",
        "--exit-on-error",
        "--single-transaction",
        f"--dbname={database['PGDATABASE']}",
    ]
    _run(env, "PG_RESTORE", arguments, database, dump)


def main(arguments: list[str], env: Mapping[str, str] = os.environ) -> int:
    parser = argparse.ArgumentParser(description="Encrypted database backups.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("new-key", help="print a new backup key")
    make = commands.add_parser("backup", help="write an encrypted copy of the database")
    make.add_argument("directory", type=Path)
    make.add_argument("--keep", type=int, help="delete all but this many newest backups")
    back = commands.add_parser("restore", help="fill an empty database from a backup")
    back.add_argument("file", type=Path)
    options = parser.parse_args(arguments)

    try:
        if options.command == "new-key":
            print(Fernet.generate_key().decode())
        elif options.command == "backup":
            print(f"Wrote {backup(options.directory, env, options.keep)}")
        else:
            restore(options.file, env)
            print("Restored. Now run `python -m app.release` on that database (docs/runbook.md).")
    except BackupError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
