"""Commands run by a person on the server.

uv run python -m app.cli create-manager
"""

import sys
from getpass import getpass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_engine
from app.services import accounts
from app.services.passwords import WeakPasswordError

USAGE = "usage: python -m app.cli create-manager"


def create_manager() -> int:
    first_name = input("First name: ")
    last_name = input("Last name: ")
    work_email = input("Work email: ")
    username = input("Username: ")
    # getpass does not show what is typed, and the password never appears in history.
    password = getpass("Password: ")
    if getpass("Password again: ") != password:
        print("The passwords do not match.", file=sys.stderr)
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


def main(arguments: list[str]) -> int:
    if arguments != ["create-manager"]:
        print(USAGE, file=sys.stderr)
        return 2
    return create_manager()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
