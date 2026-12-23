# naya status add ho toh drift pakda jaaye
from typing import get_args

from models.schemas import RETAINED_STATUSES, TurnStatus


def test_retained_statuses_are_valid_and_exclude_failed():
    assert RETAINED_STATUSES < set(get_args(TurnStatus))
    assert "failed" not in RETAINED_STATUSES