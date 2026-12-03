"""Password rules and hashing. Passwords are never stored, logged or put in errors."""

from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

MIN_LENGTH = 10

# Argon2id with the library's recommended settings. Each hash gets its own random salt.
_hasher = PasswordHasher()


class WeakPasswordError(Exception):
    """The password breaks a rule. `problems` names every broken rule."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(", ".join(problems))
        self.problems = problems


def is_too_old(changed_at: datetime, max_age_days: int) -> bool:
    """Whether a password chosen at `changed_at` must be replaced. 0 days: never."""
    return max_age_days > 0 and datetime.now(UTC) - changed_at >= timedelta(days=max_age_days)


def check_password_rules(password: str) -> None:
    problems = []
    if len(password) < MIN_LENGTH:
        problems.append("too short")
    if not any("A" <= character <= "Z" for character in password):
        problems.append("no capital letter")
    # A symbol is anything that is not a letter (in any language), digit or space.
    if not any(not c.isalnum() and not c.isspace() for c in password):
        problems.append("no symbol")
    if problems:
        raise WeakPasswordError(problems)


def hash_password(password: str) -> str:
    """Check the rules, then hash."""
    check_password_rules(password)
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
