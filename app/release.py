"""The release step: bring the database up to date before the new version serves requests.

uv run python -m app.release

1. Runs the migrations, as the database's owner (MIGRATION_DATABASE_URL).
2. If the app logs in as a different user (the one in DATABASE_URL), creates that role when
   missing and lets it read and write data only (D9): it cannot change the schema, and the
   triggers that protect the audit log are not its to remove.

Without MIGRATION_DATABASE_URL, as in development, only the migrations run.
"""

import sys

from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import create_engine, make_url, pool

from app.config import get_settings

_GRANTS = [
    "GRANT CONNECT ON DATABASE {database} TO {role}",
    "GRANT USAGE ON SCHEMA public TO {role}",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}",
    # Only a migration may say which version the schema is at.
    "REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {role}",
    # Tables that later migrations create.
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {role}",
]


class UnsafeRoleError(Exception):
    """The app's role can do more than read and write data."""


def prepare_app_role(owner_url: str, app_url: str) -> bool:
    """Create or update the app's role. False if the app and the owner are the same user."""
    owner, app = make_url(owner_url), make_url(app_url)
    if app.username is None or app.username == owner.username:
        return False
    role = sql.Identifier(app.username)
    engine = create_engine(owner, poolclass=pool.NullPool, hide_parameters=True)
    try:
        with engine.begin() as connection:
            cursor = connection.connection.cursor()
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [app.username])
            verb = "CREATE" if cursor.fetchone() is None else "ALTER"
            # The password is set on every release, so changing it means changing DATABASE_URL.
            statement = sql.SQL(verb + " ROLE {role} LOGIN PASSWORD {password}")
            cursor.execute(statement.format(role=role, password=sql.Literal(app.password or "")))
            for grant in _GRANTS:
                database = sql.Identifier(owner.database or "")
                cursor.execute(sql.SQL(grant).format(role=role, database=database))
            cursor.execute(
                "SELECT rolsuper OR rolcreaterole OR rolcreatedb "
                "OR has_schema_privilege(rolname, 'public', 'CREATE') "
                "OR EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid "
                "WHERE m.member = r.oid) "
                "FROM pg_roles r WHERE rolname = %s",
                [app.username],
            )
            row = cursor.fetchone()
            if row is None or row[0]:
                raise UnsafeRoleError(
                    f"The role '{app.username}' can do more than read and write data. "
                    "Use a new role name in DATABASE_URL and let the release create it."
                )
    finally:
        engine.dispose()
    return True


def main() -> int:
    settings = get_settings()
    command.upgrade(Config("alembic.ini"), "head")
    if settings.migration_database_url is None:
        print("Migrations done.")
        return 0
    try:
        separate = prepare_app_role(settings.migration_database_url, settings.database_url)
    except UnsafeRoleError as error:
        print(error, file=sys.stderr)
        return 1
    except Exception as error:
        # Only the kind of error: the statement that failed may hold the password.
        print(f"Could not prepare the app's role: {type(error).__name__}", file=sys.stderr)
        return 1
    print("Migrations done." + (" The app's role is ready." if separate else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
