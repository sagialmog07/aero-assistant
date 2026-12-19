"""The refusals about draft shifts (טיוטה), apart so that scheduling and shifts can share them."""


class ShiftNotDraftError(Exception):
    """Only a draft shift may be run alone, added to the plan, or removed with its people."""


class ShiftIsDraftError(Exception):
    """A draft shift was never told to anyone: it is removed, not cancelled."""
