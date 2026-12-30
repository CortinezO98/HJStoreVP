"""Regresión del registro Wompi con DB efímera, sin credenciales o red."""
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.models.models import Order, OrderChannel, OrderStatus, WompiPaymentAttempt, WompiPaymentObservation
from app.services.wompi_observations import persist_wompi_result


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    # Evitar que sqlite libere un SAVEPOINT sin transacción externa real.
    @event.listens_for(engine, "connect")
    def disable_legacy_transaction_control(connection, _):
        connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def explicit_begin(connection):
        connection.exec_driver_sql("BEGIN")

    metadata = Order.metadata
    # La sesion real puede tener listeners de auditoria registrados por otras pruebas.
    # El esquema efimero debe incluir las tablas y dependencias de esos listeners.
    metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def add_order(db, number):
    order = Order(order_number=number, channel=OrderChannel.WEB, status=OrderStatus.PENDING,
                  total_amount=Decimal("10000.00"), subtotal=Decimal("10000.00"),
                  payment_method="wompi")
    db.add(order)
    db.commit()
    return order


def tx(identifier, reference, status):
    return dict(id=identifier, reference=reference, status=status,
                amount_in_cents=1000000, currency="COP")


def fake_apply(db, order, result):
    if result["status"] == "APPROVED":
        if order.payment_ref and order.payment_ref != result["id"]:
            raise HTTPException(409, "Otra transacción aprobada")
        changed = order.status != OrderStatus.PAID
        order.status = OrderStatus.PAID
        order.payment_ref = result["id"]
        return {"status": "paid", "changed": changed}
    return {"status": "pending", "changed": False}


def process(db, order, result, *, apply=fake_apply, source="webhook", actor_user_id=None):
    return persist_wompi_result(
        db, order, result, requested_id=result["id"], environment="sandbox",
        source=source, actor_user_id=actor_user_id, apply_transaction=apply,
    )


def test_decline_then_approve_then_replay(db):
    order = add_order(db, "ORDER-1")
    assert process(db, order, tx("declined-id", "ORDER-1", "DECLINED"))["status"] == "pending"
    assert order.status == OrderStatus.PENDING
    assert process(db, order, tx("approved-id", "ORDER-1", "APPROVED"))["changed"] is True
    assert process(db, order, tx("approved-id", "ORDER-1", "APPROVED"))["changed"] is False
    assert order.payment_ref == "approved-id"
    assert db.query(WompiPaymentAttempt).count() == 2
    assert db.query(WompiPaymentObservation).count() == 2


def test_duplicate_approval_preserves_original_and_records_conflict(db):
    order = add_order(db, "ORDER-2")
    process(db, order, tx("approved-id", "ORDER-2", "APPROVED"))
    for _ in range(2):
        with pytest.raises(HTTPException) as err:
            process(db, order, tx("duplicate-id", "ORDER-2", "APPROVED"))
        assert err.value.status_code == 409
    assert order.payment_ref == "approved-id"
    assert db.query(WompiPaymentAttempt).filter_by(transaction_id="duplicate-id").one().needs_review
    assert db.query(WompiPaymentObservation).filter_by(outcome="conflict").count() == 1


def test_partial_transition_rolls_back_but_conflict_persists(db):
    order = add_order(db, "ORDER-3")

    def failing_apply(db, order, result):
        order.status = OrderStatus.PAID
        order.payment_ref = result["id"]
        db.flush()
        raise HTTPException(409, "No fue posible completar transición")

    with pytest.raises(HTTPException):
        process(db, order, tx("attempt-id", "ORDER-3", "APPROVED"), apply=failing_apply)
    assert order.status == OrderStatus.PENDING and order.payment_ref is None
    assert db.query(WompiPaymentAttempt).one().needs_review
    assert db.query(WompiPaymentObservation).one().outcome == "conflict"


def test_same_transaction_cannot_be_reassigned_to_other_order(db):
    first = add_order(db, "ORDER-4")
    second = add_order(db, "ORDER-5")
    process(db, first, tx("same-id", "ORDER-4", "APPROVED"))
    with pytest.raises(HTTPException) as err:
        process(db, second, tx("same-id", "ORDER-5", "APPROVED"))
    assert err.value.status_code == 409
    assert second.status == OrderStatus.PENDING
    assert db.query(WompiPaymentAttempt).one().order_id == first.id


def test_customer_mismatched_reference_does_not_create_or_poison_attempt(db):
    order = add_order(db, "ORDER-6")
    with pytest.raises(HTTPException):
        process(db, order, tx("foreign-id", "OTHER-ORDER", "APPROVED"), source="customer")
    assert db.query(WompiPaymentAttempt).count() == 0


def test_unknown_order_has_persistent_diagnostic(db):
    with pytest.raises(HTTPException) as err:
        process(db, None, tx("unknown-order-id", "NO-ORDER", "APPROVED"))
    assert err.value.status_code == 404
    attempt = db.query(WompiPaymentAttempt).one()
    assert attempt.order_id is None and attempt.needs_review
    assert db.query(WompiPaymentObservation).one().reason_code == "order_not_found"


def test_manual_observation_requires_actor_and_deduplicates_per_operator(db):
    order = add_order(db, "ORDER-7")
    result = tx("admin-id", "ORDER-7", "DECLINED")
    with pytest.raises(ValueError):
        process(db, order, result, source="admin")
    with pytest.raises(ValueError):
        process(db, order, result, source="webhook", actor_user_id=41)
    assert db.query(WompiPaymentAttempt).count() == 0
    process(db, order, result, source="admin", actor_user_id=41)
    process(db, order, result, source="admin", actor_user_id=41)
    process(db, order, result, source="admin", actor_user_id=42)
    assert db.query(WompiPaymentAttempt).count() == 1
    observations = db.query(WompiPaymentObservation).all()
    assert len(observations) == 2
    assert sorted(o.actor_user_id for o in observations) == [41, 42]


def test_admin_wrong_reference_does_not_poison_attempt(db):
    order = add_order(db, "ORDER-8")
    with pytest.raises(HTTPException) as error:
        process(db, order, tx("foreign-id", "OTHER-ORDER", "APPROVED"),
                source="admin", actor_user_id=41)
    assert error.value.status_code == 409
    assert db.query(WompiPaymentAttempt).count() == 0
    assert order.status == OrderStatus.PENDING
