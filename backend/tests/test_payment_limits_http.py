"""Regresiones HTTP sobre SQLite efímera y cuotas simuladas, sin proveedores."""
from unittest.mock import AsyncMock

import pytest
from redis.exceptions import RedisError

from app.api.v1.endpoints import payments, commerce_operations
from app.core.deps import require_admin, require_super_admin
from app.models.models import Order
from types import SimpleNamespace
from tests.test_phase_e3_payment_operations import (
    _order, _snapshot, _tx, TestingSession, setup_db, client, auth_headers,
)


@pytest.mark.parametrize("method", ["wompi", "addi", "sistecreditos"])
@pytest.mark.parametrize("status", [429, 503])
def test_initiation_blocked_before_provider_or_intent(client, auth_headers, monkeypatch,
                                                       payment_limit_redis, method, status):
    order, inv = _order(client, auth_headers)
    before = _snapshot(order["id"], inv)
    for enabled in ("wompi_enabled", "addi_enabled", "sistecreditos_enabled"):
        monkeypatch.setattr(payments, enabled, lambda: True)
    monkeypatch.setattr(payments.settings, "WOMPI_REDIRECT_URL", "https://example.invalid/return")
    addi = AsyncMock(side_effect=AssertionError("llamada prohibida"))
    siste = AsyncMock(side_effect=AssertionError("llamada prohibida"))
    def tripwire(*args, **kwargs):
        pytest.fail("checkout prohibido")
    monkeypatch.setattr(payments, "create_addi_application", addi)
    monkeypatch.setattr(payments, "build_sistecreditos_url", siste)
    monkeypatch.setattr(payments, "build_checkout_url", tripwire)
    def reject(*args):
        if status == 503:
            raise RedisError("offline")
        return 0
    monkeypatch.setattr(payment_limit_redis, "eval", reject)
    response = client.post("/api/v1/payments/initiate", headers=auth_headers,
                           json={"order_number": order["order_number"], "method": method})
    assert response.status_code == status, response.text
    assert response.headers["Retry-After"] == "60"
    addi.assert_not_awaited()
    siste.assert_not_awaited()
    assert _snapshot(order["id"], inv) == before
    with TestingSession() as db:
        row = db.get(Order, order["id"])
        assert row.payment_method is None and row.payment_ref is None


def test_wompi_webhook_rejection_does_not_acknowledge_or_fetch(client, auth_headers, monkeypatch,
                                                              payment_limit_redis):
    order, inv = _order(client, auth_headers)
    before = _snapshot(order["id"], inv)
    monkeypatch.setattr(payments, "wompi_enabled", lambda: True)
    monkeypatch.setattr(payments.settings, "WOMPI_ENV", "sandbox")
    fetch = AsyncMock(side_effect=AssertionError("llamada prohibida"))
    monkeypatch.setattr(payments, "get_wompi_transaction", fetch)
    event = {"event": "transaction.updated", "environment": "test",
             "data": {"transaction": _tx(order)}}
    monkeypatch.setattr(payments, "verify_wompi_sig", lambda *_: False)
    url = "/api/v1/payments/webhook/wompi"
    assert client.post(url, json=event).status_code == 401
    assert payment_limit_redis.evaluations == 0
    monkeypatch.setattr(payments, "verify_wompi_sig", lambda *_: True)
    monkeypatch.setattr(payment_limit_redis, "eval", lambda *_: 0)
    response = client.post(url, json=event)
    assert response.status_code == 429 and response.headers["Retry-After"] == "60"
    fetch.assert_not_awaited()
    assert _snapshot(order["id"], inv) == before


def test_customer_reconciliation_quota_precedes_provider(client, auth_headers, monkeypatch,
                                                          payment_limit_redis):
    order, inv = _order(client, auth_headers)
    before = _snapshot(order["id"], inv)
    fetch = AsyncMock(side_effect=AssertionError("llamada prohibida"))
    monkeypatch.setattr(payments, "wompi_enabled", lambda: True)
    monkeypatch.setattr(payments, "get_wompi_transaction", fetch)
    monkeypatch.setattr(payment_limit_redis, "eval", lambda *_: 0)
    response = client.post("/api/v1/payments/wompi/reconcile", headers=auth_headers,
                           json={"order_number": order["order_number"], "transaction_id": "TX-1"})
    assert response.status_code == 429, response.text
    fetch.assert_not_awaited()
    assert _snapshot(order["id"], inv) == before


def test_admin_read_only_and_reconcile_share_quota(client, auth_headers, monkeypatch,
                                                   payment_limit_redis):
    from app.services import payment_limits
    order, inv = _order(client, auth_headers)
    transaction = _tx(order, "PENDING")
    with TestingSession() as db:
        row = db.get(Order, order["id"])
        row.payment_method, row.payment_ref = "wompi", transaction["id"]
        db.commit()
    before = _snapshot(order["id"], inv)
    actor = SimpleNamespace(id=123)
    for dependency in (require_admin, require_super_admin):
        monkeypatch.setitem(client.app.dependency_overrides, dependency, lambda: actor)
    for module in (payments, commerce_operations):
        monkeypatch.setattr(module, "wompi_enabled", lambda: True)
    read_fetch = AsyncMock(return_value=transaction)
    admin_fetch = AsyncMock(side_effect=AssertionError("llamada prohibida"))
    monkeypatch.setattr(commerce_operations, "get_wompi_transaction", read_fetch)
    monkeypatch.setattr(payments, "get_wompi_transaction", admin_fetch)
    monkeypatch.setitem(payment_limits.POLICIES, ("wompi", "admin"), (1, 1, 1))
    read = client.get(f"/api/v1/commerce-operations/wompi-verify/{order['id']}", headers=auth_headers)
    assert read.status_code == 200, read.text
    response = client.post("/api/v1/payments/wompi/admin-reconcile", headers=auth_headers,
                           json={"order_number": order["order_number"], "transaction_id": transaction["id"]})
    assert response.status_code == 429, response.text
    read_fetch.assert_awaited_once()
    admin_fetch.assert_not_awaited()
    assert _snapshot(order["id"], inv) == before
