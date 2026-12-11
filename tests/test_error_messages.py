"""Every error code the API can answer with has a Hebrew message in the frontend.

The screens show `messages[code]`. A code without one would show a generic message, so a
new code must come with its Hebrew text. The codes are collected from the source code,
so nobody has to remember to list them.
"""

import ast
import re
from pathlib import Path

from app.services.audit import Action

ROOT = Path(__file__).resolve().parent.parent
MESSAGES = ROOT / "frontend" / "src" / "api" / "messages.ts"

# Calls whose string argument at this position is an error code.
CODE_ARGUMENT = {
    "ApiError": 1,
    "error_response": 1,
    "InvalidMissionError": 0,
    "SharedLeadError": 0,
}


def _name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _codes_in(tree: ast.AST) -> set[str]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            position = CODE_ARGUMENT.get(_name(node) or "")
            if position is not None and len(node.args) > position:
                argument = node.args[position]
                if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                    found.add(argument.value)
        # A table from a service's exceptions to (status, code), as in api/drafts.py.
        if isinstance(node, ast.AnnAssign) and isinstance(node.value, ast.Dict):
            if isinstance(node.target, ast.Name) and node.target.id == "_REFUSALS":
                for value in node.value.values:
                    assert isinstance(value, ast.Tuple)
                    code = value.elts[1]
                    assert isinstance(code, ast.Constant) and isinstance(code.value, str)
                    found.add(code.value)
        # `refusal` in protection.py returns (status, code).
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Tuple):
            parts = node.value.elts
            if len(parts) == 2 and isinstance(parts[1], ast.Constant):
                if isinstance(parts[1].value, str):
                    found.add(parts[1].value)
        # The framework's own errors, mapped in errors.py.
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "_FRAMEWORK_CODES"
            for target in node.targets
        ):
            assert isinstance(node.value, ast.Dict)
            found |= {
                v.value
                for v in node.value.values
                if isinstance(v, ast.Constant) and isinstance(v.value, str)
            }
    return found


def api_codes() -> set[str]:
    codes: set[str] = {"http_error"}  # the fallback in errors.py
    for path in (ROOT / "app").rglob("*.py"):
        codes |= _codes_in(ast.parse(path.read_text()))
    return codes


def hebrew_messages() -> set[str]:
    return set(re.findall(r"^\s+([a-z_]+): \"", MESSAGES.read_text(), re.MULTILINE))


def test_every_api_error_code_has_a_hebrew_message() -> None:
    assert sorted(api_codes() - hebrew_messages()) == []


def test_no_message_is_left_for_a_code_that_is_gone() -> None:
    assert sorted(hebrew_messages() - api_codes()) == []


def test_the_collector_finds_known_codes() -> None:
    codes = api_codes()

    assert {"not_logged_in", "stale_data", "cross_site_request", "not_found"} <= codes
    assert {"same_tool", "remove_shared_lead_first", "weak_password"} <= codes


def test_every_audit_action_has_a_hebrew_label() -> None:
    page = (ROOT / "frontend" / "src" / "pages" / "manager" / "AuditLogPage.tsx").read_text()
    block = page.split("const ACTION_LABEL", 1)[1].split("};", 1)[0]
    labelled = set(re.findall(r"^\s+([a-z_]+): ", block, re.MULTILINE))

    assert labelled == {action.value for action in Action}


def notification_kinds() -> set[str]:
    """Every kind passed to `notify`, collected from the source."""
    found = set()
    for path in (ROOT / "app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and _name(node) == "notify" and len(node.args) > 2:
                kind = node.args[2]
                assert isinstance(kind, ast.Constant), f"{path.name}: spell the kind out"
                found.add(str(kind.value))
    return found


def test_every_notification_kind_has_a_hebrew_sentence() -> None:
    source = (ROOT / "frontend" / "src" / "notifications" / "describe.ts").read_text()
    block = source.split("const KINDS", 1)[1].split("\n};", 1)[0]
    described = set(re.findall(r"^  ([a-z_]+): ", block, re.MULTILINE))

    assert described == notification_kinds()
