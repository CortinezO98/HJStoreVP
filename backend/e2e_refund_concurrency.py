"""Pruebas de posventa con MariaDB temporal y dos sesiones independientes.

SOLO ejecutar dentro de backend-e2e de docker-compose.e2e.yml.
No usar con una base existente. Sin pasarelas, HTTP externo ni SMTP.
Las rutas se invocan como funciones para probar exclusivamente la transacción;
autorización HTTP, rate limiting y notificaciones se prueban por separado.
"""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4


def guard():
    if not __debug__:
        raise RuntimeError("Bloqueado: las aserciones deben estar habilitadas")
    url = urlsplit(os.environ.get("DATABASE_URL", ""))
    if (os.environ.get("HJSTORE_E2E_REFUNDS") != "1"
            or url.hostname != "db-e2e" or url.path != "/hjstore_e2e"
            or os.environ.get("ENVIRONMENT") != "development"):
        raise RuntimeError("Bloqueado: no es el contenedor de BD E2E temporal autorizado")
    for name in ("WOMPI_ALLOW_LIVE_PAYMENTS", "EMAIL_LIVE_DELIVERY_ALLOWED",
                 "CART_RECOVERY_LIVE_ALLOWED"):
        if os.environ.get(name, "false").lower() != "false":
            raise RuntimeError(f"Bloqueado: {name}")


def main():
    guard()  # Antes de importar la configuración de la aplicación.
    from fastapi import HTTPException
    from sqlalchemy import text
    from app.db.session import SessionLocal, engine
    from app.api.v1.endpoints import post_sale
    from app.models.models import (
        LoyaltyLedger, Order, OrderChannel, OrderItem, OrderStatus,
        PostSaleCase, PostSaleEvent, Product, User, UserRole,
    )
    from app.services.engagement import award_paid_order

    url = engine.url
    if (url.host != "db-e2e" or url.database != "hjstore_e2e"
            or engine.dialect.name not in ("mysql", "mariadb")):
        raise RuntimeError("Bloqueado: el engine no apunta a MariaDB E2E")
    with engine.connect() as conn:
        if conn.execute(text("SELECT DATABASE()")).scalar_one() != "hjstore_e2e":
            raise RuntimeError("Bloqueado: esquema inesperado")
        if "mariadb" not in conn.execute(text("SELECT VERSION()")).scalar_one().lower():
            raise RuntimeError("Bloqueado: no es MariaDB")
        engines = dict(conn.execute(text(
            "SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN "
            "('orders','order_items','post_sale_cases','post_sale_events','loyalty_ledger')"
        )).all())
        if len(engines) != 5 or any(value != "InnoDB" for value in engines.values()):
            raise RuntimeError("Bloqueado: falta esquema E2E o tablas InnoDB")

    run_id = uuid4().hex
    with SessionLocal() as db:
        customer = User(email=f"refund-{run_id}@example.com",
                        full_name="Cliente E2E sintetico",
                        hashed_password="not-a-login-password", role=UserRole.CUSTOMER,
                        active=True, deleted=False)
        admin = User(email=f"refund-admin-{run_id}@example.com",
                     full_name="Admin E2E sintetico",
                     hashed_password="not-a-login-password", role=UserRole.SUPER_ADMIN,
                     active=True, deleted=False)
        product = Product(name="Producto sintetico devoluciones",
                          slug=f"e2e-refund-{run_id}", sku=f"REFUND-{run_id}",
                          cost_price=Decimal("400"), sale_price=Decimal("800"),
                          margin_pct=Decimal("100"), active=True, featured=False)
        db.add_all([customer, admin, product])
        db.flush()
        customer_id, admin_id, product_id = customer.id, admin.id, product.id
        db.commit()

    def create_order(qty, price, discount="0.00"):
        price, discount = Decimal(price), Decimal(discount)
        subtotal = qty * price
        with SessionLocal() as db:
            order = Order(
                order_number="E2E-REF-" + uuid4().hex, customer_id=customer_id,
                channel=OrderChannel.WEB, status=OrderStatus.PAID,
                subtotal=subtotal, discount_amount=discount,
                shipping_amount=Decimal("0"), total_amount=subtotal - discount,
                total_cost=qty * Decimal("400"), payment_method="wompi",
                payment_ref="SYNTHETIC-" + uuid4().hex, paid_at=datetime.utcnow(),
            )
            db.add(order)
            db.flush()
            line = OrderItem(order_id=order.id, product_id=product_id,
                             product_name="Producto sintetico", product_sku=f"REFUND-{run_id}",
                             qty=qty, unit_price=price, cost_price=Decimal("400"),
                             margin_pct=Decimal("100"))
            db.add(line)
            award_paid_order(db, order)
            db.flush()
            ids = order.id, line.id
            db.commit()
            return ids

    def seed_received(order_id, item_id, estimate):
        with SessionLocal() as db:
            case = PostSaleCase(
                order_id=order_id, order_item_id=item_id, customer_id=customer_id,
                kind="return", reason="Prueba E2E", description="Recepcion sintetica E2E",
                qty=1, refund_amount=Decimal(estimate), status="received",
                refund_status="not_requested",
            )
            db.add(case)
            db.flush()
            case_id = case.id
            db.commit()
            return case_id

    def race(order_actor_actions):
        start = Barrier(2)

        def worker(order_id, actor_id, action):
            with SessionLocal() as db:
                # Abrir explícitamente una instantánea anterior a la contención.
                db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
                connection_id = db.execute(text("SELECT CONNECTION_ID()")).scalar_one()
                isolation = db.execute(text("SELECT @@tx_isolation")).scalar_one()
                assert isolation.upper() == "REPEATABLE-READ", isolation
                actor = db.get(User, actor_id)
                db.query(PostSaleCase.id).filter_by(order_id=order_id).all()
                start.wait(timeout=15)
                try:
                    result = action(db, actor)
                    return 200, result, connection_id
                except HTTPException as exc:
                    db.rollback()
                    return exc.status_code, exc.detail, connection_id

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker, *args) for args in order_actor_actions]
            results = [future.result(timeout=75) for future in futures]
        assert results[0][2] != results[1][2], "Se requieren conexiones diferentes"
        return results

    def request_case(case_id):
        def action(db, actor):
            return post_sale.request_external_refund(
                case_id, post_sale.RefundRequestIn(note="Reserva E2E sintetica"),
                db=db, admin=actor,
            )
        return action

    def record_case(case_id, amount, reference):
        def action(db, actor):
            return post_sale.record_external_refund(
                case_id,
                post_sale.RecordRefundIn(
                    external_reference=reference,
                    confirmation_note="Movimiento externo sintetico, sin transferencia real",
                    explicitly_verified_externally=True,
                    confirmed_amount=str(amount), confirmed_currency="COP",
                ),
                db=db, admin=actor,
            )
        return action

    # Únicamente se neutralizan los efectos fuera de la transacción estudiada.
    # PostSaleEvent, cuotas, estados, locks y fidelización son los reales.
    with patch.object(post_sale, "hit_rate_limit", return_value=None), patch.object(
        post_sale, "enqueue_order_notification", return_value=None
    ):
        oid, item_id = create_order(1, "800.00")

        def create_claim(db, actor):
            return post_sale.create_case(
                post_sale.CaseCreate(order_id=oid, kind="return", order_item_id=item_id,
                                     qty=1, reason="Prueba E2E", description="Solicitud sintetica"),
                request=None, db=db, user=actor,
            )

        result = race([(oid, customer_id, create_claim)] * 2)
        assert sorted(row[0] for row in result) == [200, 409], result
        with SessionLocal() as db:
            assert db.query(PostSaleCase).filter_by(order_id=oid).count() == 1
        print("OK 1/4: una sola devolucion por la ultima unidad")

        # El centavo residual debe asignarse una única vez incluso si las
        # solicitudes leyeron la misma instantánea antes del bloqueo.
        oid, item_id = create_order(2, "800.00", "399.99")
        ids = [seed_received(oid, item_id, "800.00") for _ in range(2)]
        result = race([(oid, admin_id, request_case(cid)) for cid in ids])
        assert sorted(row[0] for row in result) == [200, 200], result
        with SessionLocal() as db:
            rows = db.query(PostSaleCase).filter_by(order_id=oid).all()
            amounts = {row.id: row.refund_amount for row in rows}
            assert sorted(amounts.values()) == [Decimal("600.00"), Decimal("600.01")]
            assert sum(amounts.values()) == Decimal("1200.01")
            assert all(row.refund_status == "pending_external" for row in rows)
        result = race([
            (oid, admin_id, record_case(cid, amounts[cid], f"E2E-{run_id}-{index}"))
            for index, cid in enumerate(ids)
        ])
        assert sorted(row[0] for row in result) == [200, 200], result
        with SessionLocal() as db:
            cases = db.query(PostSaleCase).filter_by(order_id=oid).all()
            assert all(row.refund_status == "externally_recorded" for row in cases)
            assert sum(row.refund_amount for row in cases) == Decimal("1200.01")
            ledger = db.query(LoyaltyLedger).filter_by(order_id=oid).all()
            assert sorted(row.points_delta for row in ledger) == [-1, 1]
            assert db.query(PostSaleEvent).filter(
                PostSaleEvent.case_id.in_(ids),
                PostSaleEvent.action == "refund_externally_recorded",
            ).count() == 2
            assert db.get(Order, oid).total_amount == Decimal("1200.01")
        print("OK 2/4: centavo residual y puntos correctos con dos reembolsos simultaneos")

        oid, item_id = create_order(1, "2000.00")
        cid = seed_received(oid, item_id, "2000.00")
        with SessionLocal() as db:
            request_case(cid)(db, db.get(User, admin_id))
        result = race([
            (oid, admin_id, record_case(cid, "2000.00", f"E2E-{run_id}-duplicate-{i}"))
            for i in range(2)
        ])
        assert sorted(row[0] for row in result) == [200, 409], result
        with SessionLocal() as db:
            case = db.get(PostSaleCase, cid)
            assert case.refund_status == "externally_recorded"
            assert db.query(PostSaleEvent).filter_by(
                case_id=cid, action="refund_externally_recorded"
            ).count() == 1
            assert sorted(row.points_delta for row in db.query(LoyaltyLedger).filter_by(
                order_id=oid
            ).all()) == [-2, 2]
        print("OK 3/4: un solo registro externo y un solo ajuste de puntos")

        # Referencia globalmente única: dos pedidos distintos no pueden
        # apropiarse del mismo comprobante. Un deadlock recuperable exige
        # consultar el estado y repetir solo el registro, nunca una transferencia.
        pairs = []
        for _ in range(2):
            oid, item_id = create_order(1, "2000.00")
            cid = seed_received(oid, item_id, "2000.00")
            with SessionLocal() as db:
                request_case(cid)(db, db.get(User, admin_id))
            pairs.append((oid, cid))
        ref = f"E2E-{run_id}-shared-reference"
        results = race([
            (oid, admin_id, record_case(cid, "2000.00", ref)) for oid, cid in pairs
        ])
        assert sorted(row[0] for row in results) in ([200, 409], [200, 503]), results
        with SessionLocal() as db:
            ids = [cid for _, cid in pairs]
            cases = db.query(PostSaleCase).filter(PostSaleCase.id.in_(ids)).all()
            assert sum(row.refund_status == "externally_recorded" for row in cases) == 1
            assert sum(row.refund_reference == ref for row in cases) == 1
            loser = next(row.id for row in cases if row.refund_status == "pending_external")
        with SessionLocal() as db:
            try:
                record_case(loser, "2000.00", ref)(db, db.get(User, admin_id))
            except HTTPException as exc:
                assert exc.status_code == 409, exc.detail
                db.rollback()
            else:
                raise AssertionError("Una referencia externa no puede usarse en dos pedidos")
        print("OK 4/4: referencia global no duplicada entre pedidos concurrentes")

    print("REM-03.B MariaDB aislada: 4 escenarios OK. Datos sinteticos en BD temporal.")


if __name__ == "__main__":
    main()
