"""Persistencia mínima de resultados consultados en Wompi.

No almacena payload, firmas, llaves ni datos de tarjeta.
El llamador debe haber autenticado el evento, al dueño del pedido o al
superadministrador, consultado al proveedor y bloqueado el pedido si existe.
"""
from datetime import datetime
import hashlib
import json
import re

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.models import Order, WompiPaymentAttempt, WompiPaymentObservation

VALID_STATUS = {"PENDING", "APPROVED", "DECLINED", "ERROR", "VOIDED"}


def _metadata(tx: dict, requested_id: str) -> tuple[str, str, int | None, str | None, str]:
    raw_id = tx.get("id")
    if not isinstance(raw_id, (str, int)) or isinstance(raw_id, bool):
        raise HTTPException(409, "Identidad de transacción Wompi inválida")
    tx_id = str(raw_id)
    if tx_id != str(requested_id) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", tx_id):
        raise HTTPException(409, "Identidad de transacción Wompi inconsistente")
    reference = tx.get("reference")
    if not isinstance(reference, str) or not reference or len(reference) > 255:
        raise HTTPException(409, "Referencia Wompi inválida")
    raw_amount = tx.get("amount_in_cents")
    amount = raw_amount if type(raw_amount) is int and 0 <= raw_amount <= 2**63 - 1 else None
    raw_currency = tx.get("currency")
    currency = raw_currency if isinstance(raw_currency, str) and re.fullmatch(r"[A-Z]{3}", raw_currency) else None
    raw_status = tx.get("status")
    status = raw_status if isinstance(raw_status, str) and raw_status in VALID_STATUS else "UNKNOWN"
    return tx_id, reference, amount, currency, status


def _record_observation(db, attempt, source, metadata, outcome, reason, actor_user_id):
    _, reference, amount, currency, status = metadata
    # No repetir una observación idéntica por cada reentrega del webhook.
    key = json.dumps(
        [attempt.id, source, reference, amount, currency, status, outcome, reason, actor_user_id],
        ensure_ascii=True, separators=(",", ":"),
    )
    fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()
    prior = db.query(WompiPaymentObservation).filter_by(
        fingerprint=fingerprint
    ).with_for_update().first()
    if prior is None:
        db.add(WompiPaymentObservation(
            attempt_id=attempt.id, fingerprint=fingerprint, source=source,
            actor_user_id=actor_user_id,
            observed_reference=reference, observed_amount=amount,
            observed_currency=currency, provider_status=status,
            outcome=outcome, reason_code=reason,
        ))
    attempt.last_observed_status = status
    attempt.last_outcome = outcome
    attempt.last_seen_at = datetime.utcnow()
    # Una observación posterior nunca oculta un conflicto anterior.
    if outcome == "conflict":
        attempt.needs_review = True


def persist_wompi_result(
    db: Session, order: Order | None, tx: dict, *, requested_id: str,
    environment: str, source: str, apply_transaction, event_reference_mismatch: bool = False,
    actor_user_id: int | None = None,
) -> dict:
    """Confirmar de forma atómica el resultado local y su evidencia.

    Los conflictos de negocio se conservan tras revertir un SAVEPOINT.
    El endpoint recibe el mismo error HTTP, sin confirmar un pago inválido.
    """
    if environment not in ("sandbox", "production") or source not in ("webhook", "customer", "admin"):
        raise ValueError("Origen de observación no permitido")
    if source == "admin":
        if type(actor_user_id) is not int or actor_user_id <= 0:
            raise ValueError("Actor administrativo obligatorio")
    elif actor_user_id is not None:
        raise ValueError("Actor administrativo no permitido en este origen")
    metadata = _metadata(tx, requested_id)
    tx_id, reference, amount, currency, status = metadata
    # Una consulta manual no puede asociar al pedido una referencia de otro.
    # Tampoco puede crear incidencias de otro pedido mediante IDs arbitrarios.
    if source in ("customer", "admin") and (order is None or order.order_number != reference):
        raise HTTPException(409, "Referencia Wompi no corresponde al pedido")
    local_id = order.id if order is not None else None
    try:
        attempt = db.query(WompiPaymentAttempt).filter_by(
            environment=environment, transaction_id=tx_id
        ).populate_existing().with_for_update().first()
        if attempt is None:
            attempt = WompiPaymentAttempt(
                environment=environment, transaction_id=tx_id, order_id=local_id,
                reference=reference, amount_in_cents=amount, currency=currency,
                last_observed_status=status, last_outcome="observed",
            )
            db.add(attempt)
            db.flush()  # Restricción única antes de cualquier transición del pedido.
        error = None
        reason = None
        result = None
        if (attempt.transaction_id != tx_id or attempt.reference != reference
                or attempt.order_id != local_id
                or attempt.amount_in_cents != amount or attempt.currency != currency):
            reason = "attempt_identity_conflict"
            error = HTTPException(409, "Identidad de intento Wompi contradictoria; conciliar")
        elif event_reference_mismatch:
            reason = "event_reference_conflict"
            error = HTTPException(409, "Referencia del evento no coincide")
        elif order is None:
            reason = "order_not_found"
            error = HTTPException(404, "Pedido no encontrado; conciliación requerida")
        elif status == "UNKNOWN":
            reason = "unknown_provider_status"
            error = HTTPException(409, "Estado Wompi desconocido; conciliación requerida")
        else:
            try:
                # El bloqueo de la orden y la evidencia quedan fuera del SAVEPOINT.
                # Si mark_paid falla a mitad de sus cambios, no se confirma stock
                # ni se emiten efectos comerciales parciales al guardar el conflicto.
                with db.begin_nested():
                    result = apply_transaction(db, order, tx)
                    db.flush()
            except HTTPException as exc:
                reason = "order_transition_rejected"
                error = exc

        if error is not None:
            _record_observation(db, attempt, source, metadata, "conflict", reason, actor_user_id)
            db.commit()
            raise error
        # No depende de changed: un reintento fallido o reentrega también
        # debe conservar evidencia, aunque no cambie la orden.
        _record_observation(db, attempt, source, metadata, result["status"], None, actor_user_id)
        db.commit()
        return result
    except IntegrityError:
        # Otra petición concurrente reservó esta identidad o evidencia.
        # No confirmar cambios parciales; la petición podrá reintentarse.
        db.rollback()
        raise HTTPException(503, "Conflicto de persistencia Wompi; reintentar consulta") from None
