"""Cuotas de pago distribuidas, independientes de los límites de autenticación."""
from __future__ import annotations

import logging
from fastapi import HTTPException
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool

from app.services.auth_protection import _client, _key
from app.core.config import settings

logger = logging.getLogger(__name__)
WINDOW_SECONDS = 60

# (límite por actor/transacción, presupuesto compartido, coste de la operación).
# Los presupuestos remotos cuentan solicitudes HTTP, incluido OAuth de Addi.
# Checkout Wompi genera un enlace local: tiene su propia cuota, no consume API.
POLICIES = {
    ("wompi", "checkout"): (10, 120, 1),
    ("wompi", "customer"): (10, 30, 1),
    ("wompi", "admin"): (30, 30, 1),
    ("wompi", "webhook"): (8, 60, 1),
    ("sistecreditos", "initiate"): (5, 20, 1),
    ("sistecreditos", "webhook"): (8, 40, 1),
    ("addi", "initiate"): (5, 20, 2),
    ("addi", "webhook"): (8, 40, 2),
}

# Redis standalone compartido: comprobar TODAS las cuotas antes de incrementar
# cualquiera. Los rechazos no consumen presupuesto. TTL fijo, no deslizante.
_RESERVE = """
local window = tonumber(ARGV[1])
for i, key in ipairs(KEYS) do
    local count = tonumber(redis.call('GET', key) or '0')
    if count + tonumber(ARGV[2*i+1]) > tonumber(ARGV[2*i]) then
        if redis.call('TTL', key) == -1 then redis.call('EXPIRE', key, window) end
        return 0
    end
end
for i, key in ipairs(KEYS) do
    redis.call('INCRBY', key, ARGV[2*i+1])
    if redis.call('TTL', key) < 0 then redis.call('EXPIRE', key, window) end
end
return 1
"""


def _unavailable():
    return HTTPException(
        status_code=503,
        detail="Verificación de cuotas de pago temporalmente no disponible",
        headers={"Retry-After": str(WINDOW_SECONDS)},
    )


def _reserve(provider: str, operation: str, identity: str | int) -> None:
    policy = POLICIES.get((provider, operation))
    if policy is None or type(identity) not in (str, int) or not str(identity) or len(str(identity)) > 180:
        raise ValueError("Política o identidad de pago inválida")
    actor_limit, shared_limit, cost = policy
    namespace = f"payment-{settings.ENVIRONMENT}-{provider}-{operation}"
    actor_key = _key(namespace + "-actor", str(identity))
    shared_key = _key(namespace + "-shared", "all")
    try:
        allowed = _client().eval(
            _RESERVE, 2, actor_key, shared_key,
            WINDOW_SECONDS, actor_limit, 1, shared_limit, cost,
        )
    except (RedisError, ValueError):
        # No registrar IDs, secretos, payloads, URLs ni mensajes de Redis.
        logger.warning("Control de cuotas de pago no disponible: %s/%s", provider, operation)
        raise _unavailable() from None
    if allowed == 0:
        logger.debug("Cuota de pago alcanzada: %s/%s", provider, operation)
        raise HTTPException(
            status_code=429,
            detail="Demasiadas solicitudes de pago; intenta más tarde",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        )
    if allowed != 1:
        raise _unavailable()


async def reserve_payment_quota(provider: str, operation: str, identity: str | int) -> None:
    """Reservar el flujo completo antes de cualquier llamada o cambio de pedido.

    Obligatorio incluso en sandbox. No depende de AUTH_RATE_LIMIT_ENABLED.
    El cliente Redis existente es síncrono; no bloquear el event loop.
    """
    await run_in_threadpool(_reserve, provider, operation, identity)
