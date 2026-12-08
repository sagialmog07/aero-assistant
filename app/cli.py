"""Commands run by a person on the server.

uv run python -m app.cli create-manager
uv run python -m app.cli reset-manager-password    # when every manager is locked out
uv run python -m app.cli unblock                   # unblock a manager
uv run python -m app.cli push-keys                 # keys for phone notifications
uv run python -m app.cli demo-data                 # made-up data, on an empty database only
"""

import base64
import os
import sys
from getpass import getpass

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import demo
from app.config import get_settings
from app.db import get_engine
from app.services.people import accounts
from app.services.people.passwords import WeakPasswordError

USAGE = (
    "usage: python -m app.cli create-manager | reset-manager-password | unblock | push-keys"
    " | demo-data"
)
PUSH_KEYS_FILE = ".env.push-keys"  # ignored by git, like every .env file


def create_manager() -> int:
    first_name = input("First name: ")
    last_name = input("Last name: ")
    work_email = input("Work email: ")
    username = input("Username: ")
    password = _ask_new_password("Password")
    if password is None:
        return 1

    try:
        with Session(get_engine()) as session:
            accounts.create_first_manager(
                session,
                first_name=first_name,
                last_name=last_name,
                work_email=work_email,
                username=username,
                password=password,
            )
            session.commit()
    except WeakPasswordError as error:
        print(f"Password rejected: {error}.", file=sys.stderr)
    except accounts.ManagerExistsError:
        print("A general manager already exists.", file=sys.stderr)
    except accounts.UsernameTakenError:
        print("That username is taken.", file=sys.stderr)
    except accounts.EmailTakenError:
        print("That email is already in use.", file=sys.stderr)
    except IntegrityError:
        # The details are not printed, because they include the password hash.
        print("The details were rejected. No field may be empty.", file=sys.stderr)
    else:
        print("The manager was created.")
        return 0
    return 1


def _ask_new_password(prompt: str) -> str | None:
    # getpass does not show what is typed, and the password never appears in history.
    password = getpass(f"{prompt}: ")
    if getpass(f"{prompt} again: ") != password:
        print("The passwords do not match.", file=sys.stderr)
        return None
    return password


def reset_manager_password() -> int:
    username = input("Manager's username: ")
    password = _ask_new_password("Temporary password")
    if password is None:
        return 1
    try:
        with Session(get_engine()) as session:
            accounts.server_reset_password(session, username, password)
            session.commit()
    except accounts.NotAManagerAccountError:
        print("No active general manager has that username.", file=sys.stderr)
    except WeakPasswordError as error:
        print(f"Password rejected: {error}.", file=sys.stderr)
    else:
        print("The password was reset. It must be replaced at the next login.")
        print("A blocked manager also needs the unblock command.")
        return 0
    return 1


def unblock() -> int:
    username = input("Manager's username: ")
    try:
        with Session(get_engine()) as session:
            accounts.server_unblock(session, username)
            session.commit()
    except accounts.NotAManagerAccountError:
        print("No active general manager has that username.", file=sys.stderr)
        return 1
    print("The manager is not blocked.")
    return 0


def push_keys() -> int:
    """A new key pair for phone notifications, written to a file only the owner can read.

    Written and not printed, so the secret does not stay in the terminal's history.
    """
    private = ec.generate_private_key(ec.SECP256R1())
    secret = private.private_numbers().private_value.to_bytes(32, "big")
    public = private.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    try:
        handle = os.open(PUSH_KEYS_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(f"{PUSH_KEYS_FILE} already exists. Delete it first.", file=sys.stderr)
        return 1
    with os.fdopen(handle, "w") as file:
        file.write(f"VAPID_PUBLIC_KEY={_base64(public)}\n")
        file.write(f"VAPID_PRIVATE_KEY={_base64(secret)}\n")
    print(f"Written to {PUSH_KEYS_FILE}. Copy both lines to the host, then delete the file.")
    return 0


def demo_data() -> int:
    """Fill an empty database with made-up people and shifts, for a demonstration.

    Asks for the database's name, so a mistyped connection string is caught before writing.
    The password, shared by every made-up account, is typed without showing.
    """
    url = make_url(get_settings().database_url)
    print(f"Database '{url.database}' on {url.host}.")
    if input("Type the database's name to fill it with made-up data: ") != url.database:
        print("Nothing was changed.", file=sys.stderr)
        return 1
    password = _ask_new_password("Password for every demo account")
    if password is None:
        return 1
    with Session(get_engine()) as session:
        try:
            created = demo.create(session, password)
        except demo.NotEmptyError:
            print("The database already has people in it. Nothing was changed.", file=sys.stderr)
            return 1
        except WeakPasswordError as error:
            print(f"Password rejected: {error}.", file=sys.stderr)
            return 1
        session.commit()
    print(f"Created. Usernames: {', '.join(created.usernames)}.")
    print(f"Published week: {created.published_week}. Open week: {created.open_week}.")
    return 0


def _base64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


COMMANDS = {
    "push-keys": push_keys,
    "create-manager": create_manager,
    "reset-manager-password": reset_manager_password,
    "unblock": unblock,
    "demo-data": demo_data,
}


def main(arguments: list[str]) -> int:
    if len(arguments) != 1 or arguments[0] not in COMMANDS:
        print(USAGE, file=sys.stderr)
        return 2
    return COMMANDS[arguments[0]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
