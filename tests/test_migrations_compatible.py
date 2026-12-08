"""A migration must also work with the previous version of the app (D14, docs/runbook.md).

The release runs the migrations while the old version still serves requests, and a rollback
puts the old code back on the new schema. So an upgrade may add, but not take away: no
dropping or renaming a table or column, and no making a column required.

This reads the migration files; it does not catch everything. A new CHECK or unique rule on
an existing table can also refuse what the old version writes, which a reviewer must judge.
"""

import ast
import re
from pathlib import Path

import pytest

VERSIONS = Path(__file__).resolve().parent.parent / "migrations" / "versions"

# Made before the app first went online (D21, 2026-12-06), so no running version depended
# on them. Do not add to this list: split the change into
# two releases instead, and remove the old column only when no version reads it.
BEFORE_LAUNCH = {
    "a06b63c4f63b": "assignment.job_role and position became required",
    "ef53bb5d727e": "user_session.last_used_at became required",
    "ee06a6cf54f4": "the certification columns of employee were dropped",
    "e62e4ea65581": "the platform columns were dropped, tool_id became required",
}

_BREAKING_SQL = re.compile(
    r"\bDROP\s+(TABLE|COLUMN)\b|\bRENAME\b|\bSET\s+NOT\s+NULL\b|\bALTER\s+COLUMN\s+\w+\s+TYPE\b",
    re.IGNORECASE,
)


def _keywords(call: ast.Call) -> dict[str, ast.expr]:
    return {keyword.arg: keyword.value for keyword in call.keywords if keyword.arg}


def _is(node: ast.expr | None, value: object) -> bool:
    return isinstance(node, ast.Constant) and node.value is value


def _problem(name: str, call: ast.Call) -> str | None:
    """What this one call does that the previous version could trip over."""
    if name in ("drop_table", "drop_column", "rename_table"):
        return name
    keywords = _keywords(call)
    if name == "alter_column":
        changes = [str(key) for key in ("new_column_name", "type_") if key in keywords]
        if _is(keywords.get("nullable"), False):
            changes.append("nullable=False")
        if _is(keywords.get("server_default"), None):
            changes.append("server_default removed")
        return f"alter_column {', '.join(changes)}" if changes else None
    if name == "add_column":
        # The old version does not send the new column, so the database must fill it.
        for column in (node for node in ast.walk(call) if isinstance(node, ast.Call)):
            options = _keywords(column)
            filled = "server_default" in options or any(
                isinstance(part, ast.Call)
                and getattr(part.func, "attr", None) in ("Computed", "Identity")
                for part in column.args
            )
            if _is(options.get("nullable"), False) and not filled:
                return "add_column that is required and has no server default"
    if name == "execute":
        text = " ".join(
            node.value
            for node in ast.walk(call)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        )
        if found := _BREAKING_SQL.search(text):
            return f"execute {found[0]}"
    return None


def breaking_changes(source: str) -> list[str]:
    """The risky calls in `upgrade()`, following the helper functions it calls."""
    functions = {
        node.name: node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)
    }
    waiting, seen, found = ["upgrade"], set[str](), []
    while waiting:
        current = waiting.pop()
        if current in seen:
            continue
        seen.add(current)
        for node in ast.walk(functions[current]):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id in functions:
                waiting.append(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                if problem := _problem(node.func.attr, node):
                    found.append(problem)
    return found


def _revision(path: Path) -> str:
    return path.name.split("_")[0]


def test_new_migrations_work_with_the_previous_version() -> None:
    broken = {
        path.name: changes
        for path in sorted(VERSIONS.glob("*.py"))
        if _revision(path) not in BEFORE_LAUNCH and (changes := breaking_changes(path.read_text()))
    }

    assert broken == {}


def test_every_listed_exception_is_a_real_one() -> None:
    risky = {
        _revision(path) for path in VERSIONS.glob("*.py") if breaking_changes(path.read_text())
    }

    assert set(BEFORE_LAUNCH) == risky & set(BEFORE_LAUNCH)


@pytest.mark.parametrize(
    "line",
    [
        'op.drop_table("site")',
        'op.drop_column("shift_demand", "notes")',
        'op.rename_table("site", "place")',
        'op.alter_column("site", "name", new_column_name="title")',
        'op.alter_column("site", "name", type_=sa.Text())',
        'op.alter_column("site", "name", nullable=False)',
        'op.alter_column("site", "name", server_default=None)',
        'op.add_column("site", sa.Column("code", sa.String(), nullable=False))',
        'op.execute("ALTER TABLE site DROP COLUMN name")',
        'op.execute("alter table site alter column name set not null")',
        "helper()",
    ],
)
def test_a_breaking_change_is_found(line: str) -> None:
    source = f'def helper():\n    op.drop_table("site")\n\ndef upgrade():\n    {line}\n'

    assert breaking_changes(source)


@pytest.mark.parametrize(
    "line",
    [
        'op.add_column("site", sa.Column("code", sa.String(), nullable=True))',
        'op.add_column("site", sa.Column("n", sa.Integer(), nullable=False, server_default="0"))',
        'op.add_column("site", sa.Column("b", sa.Boolean(), sa.Computed("true"), nullable=False))',
        'op.create_table("place", sa.Column("id", sa.Integer(), nullable=False))',
        'op.alter_column("site", "name", nullable=True)',
        'op.drop_constraint("uq_site_name", "site")',
        'op.execute("UPDATE site SET name = trim(name)")',
    ],
)
def test_an_addition_is_allowed(line: str) -> None:
    source = f'def upgrade():\n    {line}\n\ndef downgrade():\n    op.drop_table("site")\n'

    assert breaking_changes(source) == []
