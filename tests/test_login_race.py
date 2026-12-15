"""The same person logging in on several devices at the same moment (concurrency-tester)."""

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from tests.test_users_api import log_in, new_client, new_user


def test_simultaneous_logins_of_one_username_all_succeed(session: Session) -> None:
    new_user(session, "dana")

    def attempt(_: int) -> int:
        with new_client() as client:
            return log_in(client, "dana").status_code

    # Each right password clears the attempt row that another login has just created.
    # Few enough to stay under the limit of attempts from one address.
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert set(pool.map(attempt, range(6))) == {200}
