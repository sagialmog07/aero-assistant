"""Commands run by a person on the server.

uv run python -m app.cli create-manager
uv run python -m app.cli reset-manager-password    # when every manager is locked out
uv run python -m app.cli unblock                   # unblock a manager
"""

import sys
from getpass import getpass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_engine
from app.services import accounts
from app.services.passwords import WeakPasswordError

USAGE = "usage: python -m app.cli create-manager | reset-manager-password | unblock"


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


COMMANDS = {
    "create-manager": create_manager,
    "reset-manager-password": reset_manager_password,
    "unblock": unblock,
}


def main(arguments: list[str]) -> int:
    if len(arguments) != 1 or arguments[0] not in COMMANDS:
        print(USAGE, file=sys.stderr)
        return 2
    return COMMANDS[arguments[0]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
