"""lib/db.py: which transaction answers mean "refused" and which mean "try again"."""
import pytest

from lib import db
from lib.errors import TransientConflictError


@pytest.fixture
def answer(monkeypatch):
    def set_codes(*codes):
        def refuse(TransactItems):
            raise db.client.exceptions.TransactionCanceledException(
                {"Error": {"Code": "TransactionCanceledException"},
                 "CancellationReasons": [{"Code": code} for code in codes]}, "TransactWriteItems")
        monkeypatch.setattr(db.client, "transact_write_items", refuse)
    return set_codes


@pytest.mark.parametrize("code", ["TransactionConflict", "ThrottlingError", "ProvisionedThroughputExceeded"])
def test_a_short_conflict_is_tried_again(answer, code):
    answer("None", code)
    with pytest.raises(TransientConflictError):
        db.transact([])


def test_a_refused_condition_is_reported_with_its_place(answer):
    answer("None", db.CONDITION_FAILED)
    assert db.transact([]) == ["None", db.CONDITION_FAILED]


def test_an_unknown_reason_stays_an_error(answer):
    answer("ValidationError")
    with pytest.raises(db.client.exceptions.TransactionCanceledException):
        db.transact([])
