"""Signing up needs agreement to the terms of use, and the agreement is recorded."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import UserAccount
from app.services.people.accounts import TERMS_VERSION
from tests.test_limits import client, sign_up  # noqa: F401  (fixture)


def test_the_agreement_is_recorded(client: TestClient, session: Session) -> None:  # noqa: F811
    assert sign_up(client).status_code == 201

    account = session.scalars(select(UserAccount).where(UserAccount.username == "new1")).one()
    assert account.terms_version == TERMS_VERSION
    assert account.terms_accepted_at is not None


@pytest.mark.parametrize("answer", [False, None, "yes please"])
def test_no_account_without_agreement(
    client: TestClient,  # noqa: F811
    session: Session,
    answer: object,
) -> None:
    body = {
        "first_name": "New",
        "last_name": "Person",
        "work_email": "new1@example.com",
        "username": "new1",
        "password": "Correct-horse",
        "accept_terms": answer,
    }

    assert client.post("/auth/signup", json=body).status_code == 422
    assert session.scalars(select(UserAccount).where(UserAccount.username == "new1")).all() == []
