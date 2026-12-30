"""Fase E.3: conciliación simulada, invariantes de stock y operaciones.

No llama a Wompi ni a transportadoras; SQLite efímera obligatoria por conftest.
"""
from uuid import uuid4
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import payments
from app.api.v1.endpoints.payments import apply_wompi_transaction
from app.core.deps import require_super_admin
from app.models.models import (
    Inventory, Order, OrderStatus, OrderStockReservation, PostSaleCase, Shipment,
    StockMovement, WompiPaymentAttempt, WompiPaymentObservation,
)
from app.services.stock_reservations import cancel_web_order, lock_web_order
from tests.test_main import (
    TestingSession, TestWebOrderStockReservations as StockFixture,
    setup_db, client, auth_headers,
)


def _order(client, headers):
    product_id, inventory_id = StockFixture.create_stock(qty=5)
    response = client.post(
        "/api/v1/orders/web",
        json=StockFixture.payload(product_id, qty=2),
        headers={**headers, "Idempotency-Key": uuid4().hex},
    )
    assert response.status_code == 201, response.text
    return response.json(), inventory_id


def _tx(order, status="APPROVED", **changes):
    transaction = {
        "id": "E3-TX-" + str(order["id"]),
        "reference": order["order_number"],
        "amount_in_cents": int(round(order["total_amount"] * 100)),
        "currency": "COP",
        "status": status,
    }
    transaction.update(changes)
    return transaction


def _snapshot(order_id, inventory_id):
    db = TestingSession()
    try:
        return (
            db.get(Order, order_id).status,
            db.get(Inventory, inventory_id).qty_available,
            tuple(row.status for row in db.query(OrderStockReservation)
                  .filter_by(order_id=order_id).order_by(OrderStockReservation.id)),
            db.query(StockMovement).count(),
        )
    finally:
        db.close()


def _apply(order_id, transaction):
    db = TestingSession()
    try:
        locked = lock_web_order(db, order_id)
        result = apply_wompi_transaction(db, locked, transaction)
        if result["changed"]:
            db.commit()
        else:
            db.rollback()
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def test_approved_payment_replay_keeps_single_reservation(client, auth_headers):
    order, inv_id = _order(client, auth_headers)
    assert _snapshot(order["id"], inv_id)[:3] == (OrderStatus.PENDING, 3, ("held",))
    transaction = _tx(order)
    first = _apply(order["id"], transaction)
    assert first == {"status": "paid", "changed": True}
    settled = _snapshot(order["id"], inv_id)
    assert settled[:3] == (OrderStatus.PAID, 3, ("committed",))
    duplicate = _apply(order["id"], transaction)
    assert duplicate == {"status": "paid", "changed": False}
    assert _snapshot(order["id"], inv_id) == settled


@pytest.mark.parametrize("failed_status", ["DECLINED", "ERROR", "VOIDED"])
def test_failed_attempt_preserves_reservation_then_retry_can_succeed(client, auth_headers, failed_status):
    order, inv_id = _order(client, auth_headers)
    failed = _tx(order, failed_status)
    before = _snapshot(order["id"], inv_id)
    assert _apply(order["id"], failed) == {"status": "pending", "changed": True}
    assert _snapshot(order["id"], inv_id) == before
    assert _apply(order["id"], failed) == {"status": "pending", "changed": False}
    assert _snapshot(order["id"], inv_id) == before
    approved = _tx(order, id=failed["id"] + "-RETRY")
    assert _apply(order["id"], approved) == {"status": "paid", "changed": True}
    settled = _snapshot(order["id"], inv_id)
    assert settled[:3] == (OrderStatus.PAID, 3, ("committed",))
    assert _apply(order["id"], failed) == {"status": "paid", "changed": False}
    assert _apply(order["id"], approved) == {"status": "paid", "changed": False}
    assert _snapshot(order["id"], inv_id) == settled
    with pytest.raises(HTTPException) as error:
        _apply(order["id"], _tx(order, id=failed["id"] + "-DUPLICATE"))
    assert error.value.status_code == 409
    assert _snapshot(order["id"], inv_id) == settled


@pytest.mark.parametrize("change", [
    {"reference": "WEB-FORGED"},
    {"amount_in_cents": 1},
    {"currency": "USD"},
    {"id": ""},
])
def test_mismatched_provider_transaction_cannot_change_order(client, auth_headers, change):
    order, inv_id = _order(client, auth_headers)
    before = _snapshot(order["id"], inv_id)
    with pytest.raises(HTTPException) as error:
        _apply(order["id"], _tx(order, **change))
    assert error.value.status_code == 409
    assert _snapshot(order["id"], inv_id) == before


@pytest.mark.parametrize("contradictory", ["DECLINED", "ERROR", "VOIDED", "PENDING"])
def test_paid_order_rejects_contradictory_status(client, auth_headers, contradictory):
    order, inv_id = _order(client, auth_headers)
    assert _apply(order["id"], _tx(order))["changed"]
    before = _snapshot(order["id"], inv_id)
    with pytest.raises(HTTPException) as error:
        _apply(order["id"], _tx(order, contradictory))
    assert error.value.status_code == 409
    assert _snapshot(order["id"], inv_id) == before


def test_cancelled_order_rejects_late_payment(client, auth_headers):
    order, inv_id = _order(client, auth_headers)
    # Cancelar un pedido sin pago iniciado, no por un intento rechazado.
    db = TestingSession()
    try:
        locked = lock_web_order(db, order["id"])
        assert locked.payment_method is None
        assert cancel_web_order(db, locked, "Cancelación de prueba sin pago iniciado")
        db.commit()
    finally:
        db.close()
    before = _snapshot(order["id"], inv_id)
    assert before[:3] == (OrderStatus.CANCELLED, 5, ("released",))
    with pytest.raises(HTTPException) as error:
        _apply(order["id"], _tx(order, "APPROVED"))
    assert error.value.status_code == 409
    assert _snapshot(order["id"], inv_id) == before


def test_pending_cannot_dispatch_or_open_refund_case(client, auth_headers):
    order, inv_id = _order(client, auth_headers)
    dispatched = client.post(
        f"/api/v1/shipments/orders/{order['id']}/dispatch",
        json={"carrier": "Prueba", "service": "E3", "tracking_number": "E3-PENDING"},
        headers=auth_headers,
    )
    assert dispatched.status_code == 409
    claimed = client.post("/api/v1/post-sale", json={
        "order_id": order["id"],
        "kind": "return", "order_item_id": order["items"][0]["id"],
        "qty": 1, "reason": "Devolución inválida",
        "description": "No se pagó este pedido de prueba",
    }, headers=auth_headers)
    assert claimed.status_code == 409
    db = TestingSession()
    try:
        assert db.query(Shipment).count() == 0
        assert db.query(PostSaleCase).count() == 0
    finally:
        db.close()
    assert _snapshot(order["id"], inv_id)[:3] == (OrderStatus.PENDING, 3, ("held",))


def test_admin_reconciliation_recovers_verified_retry(client, auth_headers, monkeypatch):
    order, inv_id = _order(client, auth_headers)
    # Solo simular autorización para probar transición y auditoría. La protección
    # de la ruta se prueba aparte sin credenciales.
    actor = 123
    monkeypatch.setitem(client.app.dependency_overrides, require_super_admin,
                        lambda: SimpleNamespace(id=actor))
    monkeypatch.setattr(payments, "wompi_enabled", lambda: True)
    monkeypatch.setattr(payments.settings, "WOMPI_ENV", "sandbox")
    failed = _tx(order, "DECLINED")
    approved = _tx(order, id=failed["id"] + "-RETRY")
    other = _tx(order, id="FOREIGN-TX", reference="OTHER-ORDER")
    responses = {tx["id"]: tx for tx in (failed, approved, other)}
    async def fake_fetch(identifier):
        return responses[identifier]
    monkeypatch.setattr(payments, "get_wompi_transaction", fake_fetch)
    path = "/api/v1/payments/wompi/admin-reconcile"

    def reconcile(identifier):
        return client.post(path, json={
            "order_number": order["order_number"], "transaction_id": identifier,
        }, headers=auth_headers)

    before = _snapshot(order["id"], inv_id)
    assert reconcile(other["id"]).status_code == 409
    assert _snapshot(order["id"], inv_id) == before
    response = reconcile(failed["id"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "pending"
    assert _snapshot(order["id"], inv_id) == before
    response = reconcile(approved["id"])
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "paid", "changed": True}
    settled = _snapshot(order["id"], inv_id)
    assert settled[:3] == (OrderStatus.PAID, 3, ("committed",))
    assert reconcile(approved["id"]).json() == {"status": "paid", "changed": False}
    assert _snapshot(order["id"], inv_id) == settled
    db = TestingSession()
    try:
        attempts = db.query(WompiPaymentAttempt).filter_by(order_id=order["id"]).all()
        assert {a.transaction_id for a in attempts} == {failed["id"], approved["id"]}
        observations = db.query(WompiPaymentObservation).filter(
            WompiPaymentObservation.attempt_id.in_([a.id for a in attempts])
        ).all()
        assert len(observations) == 2
        assert all(a.actor_user_id == actor and a.source == "admin" for a in observations)
    finally:
        db.close()


def test_admin_reconciliation_requires_authentication(client, monkeypatch):
    def tripwire(*args, **kwargs):
        pytest.fail("Una petición anónima no debe consultar Wompi")
    monkeypatch.setattr(payments, "wompi_enabled", tripwire)
    client.cookies.clear()
    response = client.post("/api/v1/payments/wompi/admin-reconcile", json={
        "order_number": "WEB-TEST", "transaction_id": "TEST-ID",
    })
    assert response.status_code in (401, 403)
