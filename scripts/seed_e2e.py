"""Create the E2E manager account non-interactively.

Usage (called by the e2e CI job):
    uv run python scripts/seed_e2e.py

Reads from env vars so no TTY / interactive prompts are needed.
Exits 0 on success or if the manager already exists.
"""

import os
import sys

from sqlalchemy.orm import Session

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db import get_engine
from app.services.people import accounts
from app.services.people.accounts import ManagerExistsError


def main() -> int:
    username = os.environ.get("E2E_MANAGER_USER", "e2e_manager")
    password = os.environ.get("E2E_MANAGER_PASS", "E2eManager1!")
    first_name = os.environ.get("E2E_MANAGER_FIRST", "E2E")
    last_name = os.environ.get("E2E_MANAGER_LAST", "Manager")
    work_email = os.environ.get("E2E_MANAGER_EMAIL", "e2e_manager@example.com")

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
        print(f"Manager '{username}' created.")
    except ManagerExistsError:
        print(f"Manager '{username}' already exists — skipping.")
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
