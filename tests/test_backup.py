"""Backups (scripts/backup.py): what is copied comes back, and cannot be read without the key."""

import os
import shutil
import stat
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, make_url, text

from scripts.backup import BackupError, backup, main, restore
from tests.conftest import recreate_database

NAME = "דנה-לגיבוי"


def postgres_programs() -> dict[str, str]:
    """PG_DUMP and PG_RESTORE: those inside the Docker database, else the installed ones.

    The database's own programs always match its version. A newer pg_restore cannot restore
    into an older server, and a computer (or CI's) may well have newer ones installed.
    """
    if shutil.which("docker"):
        found = subprocess.run(
            ["docker", "ps", "--filter", "publish=5432", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
        ).stdout.split()
        if found:
            passed = "".join(f"-e PG{name} " for name in ("HOST", "PORT", "USER", "PASSWORD"))
            inside = f"docker exec -i {passed}-e PGDATABASE {found[0]}"
            return {"PG_DUMP": f"{inside} pg_dump", "PG_RESTORE": f"{inside} pg_restore"}
    if shutil.which("pg_dump") and shutil.which("pg_restore"):
        return {}
    # CI must run this test; a computer with no PostgreSQL programs may skip it.
    if os.environ.get("CI"):
        pytest.fail("pg_dump and pg_restore are not available")
    pytest.skip("pg_dump and pg_restore are not available")


def query(url: str, statement: str) -> object:
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            return connection.execute(text(statement)).scalar()
    finally:
        engine.dispose()


@pytest.fixture
def env(migrated_database: str) -> Iterator[dict[str, str]]:
    query(
        migrated_database,
        "INSERT INTO employee (first_name, last_name, work_email, permission_role, "
        "driver_license, shifts_per_week, is_operator, version) VALUES "
        f"('{NAME}', 'x', 'x@example.com', 'employee', 'none', 2, true, 1) RETURNING id",
    )
    url = make_url(migrated_database)
    target = url.set(database=f"{(url.database or '').removesuffix('_test')}_restore_test")
    restored = target.render_as_string(hide_password=False)
    recreate_database(restored)
    yield postgres_programs() | {
        "BACKUP_DATABASE_URL": migrated_database,
        "RESTORE_DATABASE_URL": restored,
        "BACKUP_KEY": Fernet.generate_key().decode(),
    }


def test_a_backup_comes_back_whole_and_unreadable_without_the_key(
    env: dict[str, str], tmp_path: Path
) -> None:
    path = backup(tmp_path, env)

    assert NAME.encode() not in path.read_bytes() and b"employee" not in path.read_bytes()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [file.name for file in tmp_path.iterdir()] == [path.name]

    restore(path, env)

    restored = env["RESTORE_DATABASE_URL"]
    assert query(restored, "SELECT first_name FROM employee") == NAME
    for statement in (
        "SELECT version_num FROM alembic_version",
        "SELECT count(*) FROM pg_constraint WHERE connamespace = 'public'::regnamespace",
        "SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal",
        "SELECT count(*) FROM pg_indexes WHERE schemaname = 'public'",
    ):
        assert query(restored, statement) == query(env["BACKUP_DATABASE_URL"], statement)


def test_nothing_is_restored_with_the_wrong_key_or_over_data(
    env: dict[str, str], tmp_path: Path
) -> None:
    path = backup(tmp_path, env)

    with pytest.raises(BackupError, match="Wrong key"):
        restore(path, env | {"BACKUP_KEY": Fernet.generate_key().decode()})
    tables = "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"
    assert query(env["RESTORE_DATABASE_URL"], tables) == 0

    restore(path, env)
    with pytest.raises(BackupError, match="not empty"):
        restore(path, env)


def test_only_the_newest_backups_are_kept(env: dict[str, str], tmp_path: Path) -> None:
    old = [tmp_path / f"aero-2020010{day}-000000Z.dump.enc" for day in (1, 2, 3)]
    for file in old:
        file.write_bytes(b"old")
    other = tmp_path / "notes.txt"
    other.write_text("not a backup")

    new = backup(tmp_path, env, keep=2)

    assert sorted(tmp_path.iterdir()) == sorted([old[2], new, other])


@pytest.mark.parametrize(
    ("missing", "message"),
    [("BACKUP_KEY", "Set BACKUP_KEY"), ("BACKUP_DATABASE_URL", "Set BACKUP_DATABASE_URL")],
)
def test_a_missing_setting_is_named(
    missing: str, message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = {
        "BACKUP_KEY": Fernet.generate_key().decode(),
        "BACKUP_DATABASE_URL": "postgresql://owner:Secret-1@localhost/aero",
    }
    del env[missing]

    assert main(["backup", str(tmp_path)], env) == 1

    printed = capsys.readouterr()
    assert message in printed.err and "Secret-1" not in printed.out + printed.err


def test_a_failure_does_not_print_the_password_or_leave_a_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = {
        "BACKUP_KEY": Fernet.generate_key().decode(),
        "BACKUP_DATABASE_URL": "postgresql://owner:Secret-1@localhost/aero",
        "PG_DUMP": "false",
    }

    assert main(["backup", str(tmp_path / "copies")], env) == 1

    printed = capsys.readouterr()
    assert "pg_dump failed" in printed.err and "Secret-1" not in printed.out + printed.err
    assert not (tmp_path / "copies").exists()
