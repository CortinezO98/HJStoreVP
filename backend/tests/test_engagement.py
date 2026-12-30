"""Regresiones básicas de consentimiento, carrito guardado y puntos.

No se envía SMTP real. Las pruebas integrales son la última etapa.
"""
from decimal import Decimal

from app.core.config import settings
from app.models.models import (
    CartRecoveryNotice, LoyaltyLedger, SavedCustomerCart,
    CustomerEngagementPreference, Product,
)
from app.services.cart_recovery_worker import enabled
from tests.test_main import (
    TestingSession, TestWebOrderStockReservations, client, auth_headers, setup_db,
)


from tests.registration_fixture import registration_consent


def create_customer(client, email="cliente.engagement@example.com"):
    r = client.post("/api/v1/auth/register", json={
        "full_name": "Cliente Ejemplo",
        "email": email, "password": "SecureTest123!",
        **registration_consent(client),
    })
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_preferences_are_opt_in_and_recovery_is_cancelled_when_revoked(client):
    customer = create_customer(client)
    pid, _ = TestWebOrderStockReservations.create_stock()
    default = client.get("/api/v1/engagement/preferences", headers=customer)
    assert default.status_code == 200
    assert default.json() == {
        "recovery_email_opt_in": False, "marketing_email_opt_in": False,
    }
    cart = client.put("/api/v1/engagement/cart", json={
        "items": [{"product_id": pid, "qty": 1}]
    }, headers=customer)
    assert cart.status_code == 200, cart.text
    db = TestingSession()
    assert db.query(CartRecoveryNotice).count() == 0
    db.close()

    grant = client.put("/api/v1/engagement/preferences", json={
        "recovery_email_opt_in": True, "marketing_email_opt_in": False,
    }, headers=customer)
    assert grant.status_code == 200, grant.text
    db = TestingSession()
    assert db.query(CartRecoveryNotice).filter_by(status="scheduled").count() == 1
    db.close()

    revoke = client.put("/api/v1/engagement/preferences", json={
        "recovery_email_opt_in": False, "marketing_email_opt_in": False,
    }, headers=customer)
    assert revoke.status_code == 200
    db = TestingSession()
    assert db.query(CartRecoveryNotice).filter_by(status="scheduled").count() == 0
    assert db.query(CartRecoveryNotice).filter_by(status="cancelled").count() == 1
    db.close()


def test_cart_revisions_cancel_old_reminders_and_no_prices_stored(client):
    customer = create_customer(client)
    pid, _ = TestWebOrderStockReservations.create_stock()
    assert client.put("/api/v1/engagement/preferences", json={
        "recovery_email_opt_in": True, "marketing_email_opt_in": False,
    }, headers=customer).status_code == 200
    for qty in (1, 2):
        r = client.put("/api/v1/engagement/cart", json={
            "items": [{"product_id": pid, "qty": qty}]
        }, headers=customer)
        assert r.status_code == 200, r.text
    db = TestingSession()
    cart = db.query(SavedCustomerCart).one()
    assert cart.items == [{"product_id": pid, "qty": 2}]
    assert "sale_price" not in str(cart.items)
    assert db.query(CartRecoveryNotice).filter_by(status="scheduled").count() == 1
    assert db.query(CartRecoveryNotice).filter_by(status="cancelled").count() == 1
    db.close()
    assert client.put("/api/v1/engagement/cart", json={
        "items": []
    }, headers=customer).status_code == 200
    db = TestingSession()
    assert db.query(CartRecoveryNotice).filter_by(status="scheduled").count() == 0
    db.close()


def test_paid_order_awards_points_once_and_clears_matching_cart(client):
    customer = create_customer(client)
    pid, _ = TestWebOrderStockReservations.create_stock()
    assert client.put("/api/v1/engagement/preferences", json={
        "recovery_email_opt_in": True, "marketing_email_opt_in": False,
    }, headers=customer).status_code == 200
    cart = client.put("/api/v1/engagement/cart", json={
        "items": [{"product_id": pid, "qty": 2}]
    }, headers=customer)
    assert cart.status_code == 200, cart.text
    order = client.post("/api/v1/orders/web", json=
        TestWebOrderStockReservations.payload(pid), headers=customer,
    )
    assert order.status_code == 201, order.text
    paid = client.post("/api/v1/payments/confirm-demo", json={
        "order_number": order.json()["order_number"], "method": "wompi",
    }, headers=customer)
    assert paid.status_code == 200, paid.text
    loyalty = client.get("/api/v1/engagement/loyalty", headers=customer)
    assert loyalty.status_code == 200
    assert loyalty.json()["points"] == 30
    assert loyalty.json()["redeem_enabled"] is False
    db = TestingSession()
    assert db.query(LoyaltyLedger).count() == 1
    assert db.query(SavedCustomerCart).one().items == []
    assert db.query(CartRecoveryNotice).filter_by(status="scheduled").count() == 0
    db.close()
    second = client.post("/api/v1/payments/confirm-demo", json={
        "order_number": order.json()["order_number"], "method": "wompi",
    }, headers=customer)
    assert second.status_code in (200, 409)
    db = TestingSession()
    assert db.query(LoyaltyLedger).count() == 1
    db.close()


def test_admin_cannot_access_customer_cart_and_mailer_disabled(client, auth_headers):
    response = client.get("/api/v1/engagement/cart", headers=auth_headers)
    assert response.status_code == 403
    assert enabled() is False
    overview = client.get("/api/v1/engagement/admin/overview", headers=auth_headers)
    assert overview.status_code == 200
    assert overview.json()["recovery_sent"] == 0



def test_partial_external_refunds_reverse_loyalty_cumulatively(client, auth_headers):
    customer = create_customer(client, "partial.loyalty@example.com")
    pid, _ = TestWebOrderStockReservations.create_stock()
    db = TestingSession()
    try:
        product = db.get(Product, pid)
        product.cost_price = Decimal("400")
        product.sale_price = Decimal("600")
        product.margin_pct = Decimal("50")
        db.commit()
    finally:
        db.close()
    created = client.post(
        "/api/v1/orders/web", json=TestWebOrderStockReservations.payload(pid, qty=2),
        headers=customer,
    )
    assert created.status_code == 201, created.text
    order = created.json()
    paid = client.post("/api/v1/payments/confirm-demo", json={
        "order_number": order["order_number"], "method": "wompi",
    }, headers=customer)
    assert paid.status_code == 200, paid.text
    assert client.get("/api/v1/engagement/loyalty", headers=customer).json()["points"] == 1
    for index, expected_points in enumerate((1, 0)):
        created_case = client.post("/api/v1/post-sale", json={
            "order_id": order["id"], "kind": "return",
            "order_item_id": order["items"][0]["id"], "qty": 1,
            "reason": "Prueba de puntos",
            "description": "Devolucion parcial de una unidad",
        }, headers=customer)
        assert created_case.status_code == 201, created_case.text
        path = f"/api/v1/post-sale/{created_case.json()['id']}"
        assert client.post(path + "/review", json={
            "status": "approved", "note": "Aceptacion de prueba",
        }, headers=auth_headers).status_code == 200
        assert client.post(path + "/receive", json={
            "condition": "damaged", "note": "Recepcion sintetica",
        }, headers=auth_headers).status_code == 200
        requested = client.post(path + "/request-refund", json={
            "note": "Reserva monetaria de prueba",
        }, headers=auth_headers)
        assert requested.status_code == 200, requested.text
        assert requested.json()["refund_amount"] == "600.00"
        payload = {
            "external_reference": f"LOYALTY-TEST-{index}",
            "confirmation_note": "Movimiento externo simulado en prueba",
            "explicitly_verified_externally": True,
            "confirmed_amount": "600.00", "confirmed_currency": "COP",
        }
        recorded = client.post(path + "/record-refund", json=payload, headers=auth_headers)
        assert recorded.status_code == 200, recorded.text
        assert client.post(path + "/record-refund", json=payload,
                           headers=auth_headers).status_code == 409
        assert client.get("/api/v1/engagement/loyalty",
                          headers=customer).json()["points"] == expected_points
    db = TestingSession()
    try:
        rows = db.query(LoyaltyLedger).filter_by(order_id=order["id"]).all()
        assert sorted(row.points_delta for row in rows) == [-1, 1]
    finally:
        db.close()
