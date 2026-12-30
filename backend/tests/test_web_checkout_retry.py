from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError

from app.api.v1.endpoints import orders

from uuid import uuid4 as _test_retry_uuid4

_TEST_CHECKOUT_RETRY_KEY = _test_retry_uuid4().hex


def sql_error(code):
    return OperationalError(
        "synthetic statement",
        {},
        Exception(code, "synthetic database error"),
    )


def setup_retry(monkeypatch):
    db = Mock()
    quota = Mock()
    sleeper = Mock()
    request = object()

    monkeypatch.setattr(orders, "hit_rate_limit", quota)
    monkeypatch.setattr(orders.time, "sleep", sleeper)

    return db, quota, sleeper, request


def call_order(db, request):
    return orders.create_web_order(
        data=object(),
        request=request,
        idempotency_key=_TEST_CHECKOUT_RETRY_KEY,
        db=db,
        current_user=SimpleNamespace(id=42),
    )


@pytest.mark.parametrize("code", [1213, 1205])
def test_checkout_retries_transaction_and_consumes_quota_once(
    monkeypatch, code,
):
    db, quota, sleeper, request = setup_retry(monkeypatch)
    attempts = []

    result = object()

    def attempt(**kwargs):
        attempts.append(kwargs["idempotency_key"])
        kwargs["consume_quota"]()

        if len(attempts) == 1:
            raise sql_error(code)

        return result

    monkeypatch.setattr(
        orders, "_create_web_order_once", attempt,
    )

    assert call_order(db, request) is result
    assert len(attempts) == 2
    assert attempts[0] == attempts[1]

    db.rollback.assert_called_once()
    sleeper.assert_called_once()

    quota.assert_called_once_with(
        request, "web-orders", 10, 3600, identity=42,
    )


def test_checkout_retry_preserves_insufficient_stock_conflict(
    monkeypatch,
):
    db, quota, sleeper, request = setup_retry(monkeypatch)
    attempts = []

    def attempt(**kwargs):
        attempts.append(1)
        kwargs["consume_quota"]()

        if len(attempts) == 1:
            raise sql_error(1213)

        raise HTTPException(
            status_code=409,
            detail="Stock insuficiente",
        )

    monkeypatch.setattr(
        orders, "_create_web_order_once", attempt,
    )

    with pytest.raises(HTTPException) as error:
        call_order(db, request)

    assert error.value.status_code == 409
    assert len(attempts) == 2

    db.rollback.assert_called_once()
    quota.assert_called_once()


def test_checkout_retry_exhaustion_returns_controlled_503(
    monkeypatch,
):
    db, quota, sleeper, request = setup_retry(monkeypatch)
    attempts = []

    def attempt(**kwargs):
        attempts.append(1)
        kwargs["consume_quota"]()
        raise sql_error(1213)

    monkeypatch.setattr(
        orders, "_create_web_order_once", attempt,
    )

    with pytest.raises(HTTPException) as error:
        call_order(db, request)

    assert error.value.status_code == 503
    assert error.value.headers["Retry-After"] == "1"
    assert len(attempts) == 3
    assert db.rollback.call_count == 3
    assert sleeper.call_count == 2

    quota.assert_called_once()


def test_checkout_does_not_retry_unrelated_database_errors(
    monkeypatch,
):
    db, quota, sleeper, request = setup_retry(monkeypatch)
    attempts = []

    def attempt(**kwargs):
        attempts.append(1)
        raise sql_error(1054)

    monkeypatch.setattr(
        orders, "_create_web_order_once", attempt,
    )

    with pytest.raises(OperationalError):
        call_order(db, request)

    assert len(attempts) == 1
    sleeper.assert_not_called()


def test_checkout_idempotent_replay_does_not_consume_quota(
    monkeypatch,
):
    db, quota, sleeper, request = setup_retry(monkeypatch)

    result = object()

    monkeypatch.setattr(
        orders,
        "_create_web_order_once",
        lambda **kwargs: result,
    )

    assert call_order(db, request) is result

    quota.assert_not_called()
    sleeper.assert_not_called()
    db.rollback.assert_not_called()
