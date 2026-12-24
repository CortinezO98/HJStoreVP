"""Regresiones unitarias de reintentos Wompi; no invocan proveedor ni base de datos.

Estas pruebas aíslan la decisión del endpoint. La concurrencia, persistencia y
conciliación deben comprobarse por separado con MariaDB de pruebas.
"""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import payments
from app.models.models import OrderStatus


def _order(status=OrderStatus.PENDING, method="wompi", ref=None):
    return SimpleNamespace(
        order_number="HJ-RETRY-TEST",
        total_amount=Decimal("10000.00"),
        status=status,
        payment_method=method,
        payment_ref=ref,
    )


def _tx(tx_id, provider_status, **changes):
    return {
        "id": tx_id,
        "reference": "HJ-RETRY-TEST",
        "amount_in_cents": 1000000,
        "currency": "COP",
        "status": provider_status,
        **changes,
    }


@pytest.fixture
def transitions(monkeypatch):
    def fake_mark_paid(db, order, method, reference):
        if order.status == OrderStatus.PAID:
            return False
        assert order.status == OrderStatus.PENDING
        order.status = OrderStatus.PAID
        order.payment_method = method
        order.payment_ref = reference
        return True

    mark = Mock(side_effect=fake_mark_paid)
    cancel = Mock(side_effect=AssertionError("No liberar stock por intento Wompi"))
    monkeypatch.setattr(payments, "mark_paid", mark)
    monkeypatch.setattr(payments, "cancel_web_order", cancel)
    return mark, cancel


@pytest.mark.parametrize("failure", ["DECLINED", "ERROR", "VOIDED"])
def test_failed_attempt_does_not_cancel_and_later_attempt_can_pay(transitions, failure):
    mark, cancel = transitions
    order = _order()
    assert payments.apply_wompi_transaction(None, order, _tx("failed-id", failure)) == {
        "status": "pending", "changed": False,
    }
    assert order.status == OrderStatus.PENDING
    assert order.payment_ref is None
    cancel.assert_not_called()
    mark.assert_not_called()

    assert payments.apply_wompi_transaction(None, order, _tx("approved-id", "APPROVED")) == {
        "status": "paid", "changed": True,
    }
    assert order.status == OrderStatus.PAID
    assert order.payment_ref == "approved-id"
    cancel.assert_not_called()


def test_verified_failed_attempt_without_method_preserves_payment_intent(transitions):
    order = _order(method=None)
    result = payments.apply_wompi_transaction(None, order, _tx("failed-id", "DECLINED"))
    assert result == {"status": "pending", "changed": True}
    assert order.payment_method == "wompi"
    assert order.payment_ref is None
    assert order.status == OrderStatus.PENDING
    transitions[1].assert_not_called()


@pytest.mark.parametrize("failure", ["DECLINED", "ERROR", "VOIDED"])
def test_late_failure_from_other_attempt_cannot_reverse_paid_order(transitions, failure):
    order = _order(status=OrderStatus.PAID, ref="approved-id")
    result = payments.apply_wompi_transaction(None, order, _tx("other-id", failure))
    assert result == {"status": "paid", "changed": False}
    assert order.status == OrderStatus.PAID
    assert order.payment_ref == "approved-id"
    transitions[0].assert_not_called()
    transitions[1].assert_not_called()


def test_approval_for_different_id_requires_reconciliation(transitions):
    order = _order(status=OrderStatus.PAID, ref="approved-id")
    with pytest.raises(HTTPException) as err:
        payments.apply_wompi_transaction(None, order, _tx("duplicate-id", "APPROVED"))
    assert err.value.status_code == 409
    assert order.payment_ref == "approved-id"
    transitions[0].assert_not_called()
    transitions[1].assert_not_called()


def test_void_of_confirmed_payment_requires_reconciliation(transitions):
    order = _order(status=OrderStatus.PAID, ref="approved-id")
    with pytest.raises(HTTPException) as err:
        payments.apply_wompi_transaction(None, order, _tx("approved-id", "VOIDED"))
    assert err.value.status_code == 409
    assert order.status == OrderStatus.PAID
    transitions[1].assert_not_called()


def test_cancelled_order_does_not_accept_late_approval_silently(transitions):
    order = _order(status=OrderStatus.CANCELLED)
    with pytest.raises(HTTPException) as err:
        payments.apply_wompi_transaction(None, order, _tx("late-id", "APPROVED"))
    assert err.value.status_code == 409
    transitions[0].assert_not_called()


@pytest.mark.parametrize("changes", [
    {"amount_in_cents": 1},
    {"currency": "USD"},
    {"reference": "OTHER"},
])
def test_retry_does_not_bypass_amount_currency_or_reference_validation(transitions, changes):
    order = _order()
    with pytest.raises(HTTPException) as err:
        payments.apply_wompi_transaction(None, order, _tx("approved-id", "APPROVED", **changes))
    assert err.value.status_code == 409
    assert order.status == OrderStatus.PENDING
    transitions[0].assert_not_called()
    transitions[1].assert_not_called()
