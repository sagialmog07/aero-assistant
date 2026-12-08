import pytest
from argon2 import PasswordHasher

from app.services.people import passwords

# Read when the file is loaded, before the fixture that makes hashing cheap for tests.
APP_HASHER = passwords._hasher

GOOD = "Correct-horse"


@pytest.mark.parametrize(
    "password",
    [GOOD, "Abcdefghi!", "ABCDEFGHI 1.", "Aשלוםשלום!1"],
)
def test_accepts_a_password_that_meets_the_rules(password: str) -> None:
    passwords.check_password_rules(password)


@pytest.mark.parametrize(
    ("password", "problem"),
    [
        ("Abcdefgh!", "too short"),  # nine characters
        ("abcdefghi!", "no capital letter"),
        ("Abcdefghij", "no symbol"),
        ("Abcdefghi j", "no symbol"),  # a space is not a symbol
        ("Abcdeשלוםשלום", "no symbol"),  # nor is a Hebrew letter
        ("Éabcdefghi!", "no capital letter"),  # the capital must be A to Z
    ],
)
def test_rejects_a_weak_password(password: str, problem: str) -> None:
    with pytest.raises(passwords.WeakPasswordError) as raised:
        passwords.check_password_rules(password)

    assert raised.value.problems == [problem]
    assert password not in str(raised.value)


def test_reports_every_broken_rule() -> None:
    with pytest.raises(passwords.WeakPasswordError) as raised:
        passwords.check_password_rules("abc")

    assert raised.value.problems == ["too short", "no capital letter", "no symbol"]


def test_stores_a_salted_argon2_hash() -> None:
    first, second = passwords.hash_password(GOOD), passwords.hash_password(GOOD)

    assert first.startswith("$argon2id$")
    assert GOOD not in first
    assert first != second  # a different salt each time


def test_the_app_hashes_with_the_recommended_cost() -> None:
    recommended = PasswordHasher()

    assert (APP_HASHER.time_cost, APP_HASHER.memory_cost, APP_HASHER.parallelism) == (
        recommended.time_cost,
        recommended.memory_cost,
        recommended.parallelism,
    )


def test_verifies_only_the_right_password() -> None:
    password_hash = passwords.hash_password(GOOD)

    assert passwords.verify_password(password_hash, GOOD)
    assert not passwords.verify_password(password_hash, GOOD.lower())
