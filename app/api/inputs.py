"""Input types shared by requests.

Lists that keep growing come in pages: `limit` rows, starting after the row `after_id`.
Times and days come from `services/inputs.py`, which the agent tools use too.
"""

from typing import Annotated

from fastapi import Query

from app.services.inputs import FIRST_YEAR as FIRST_YEAR
from app.services.inputs import LAST_YEAR as LAST_YEAR
from app.services.inputs import Day as Day
from app.services.inputs import EmptyIsNone as EmptyIsNone
from app.services.inputs import Moment as Moment

Limit = Annotated[int, Query(ge=1, le=100)]
AfterId = Annotated[int | None, Query(ge=1)]
