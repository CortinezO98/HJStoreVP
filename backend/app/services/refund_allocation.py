"""Distribución de descuentos y cupos monetarios de devoluciones.

Importes de mercancía únicamente. No ejecuta devoluciones externas.
Los datos monetarios provienen de los snapshots originales del pedido.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


class RefundAllocationError(ValueError):
    """Los datos históricos o la asignación no son conciliables."""


def cents(value) -> int:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise RefundAllocationError("Importe inválido") from exc
    if not amount.is_finite() or amount < 0:
        raise RefundAllocationError("Importe inválido")
    scaled = amount * 100
    if scaled != scaled.to_integral_value():
        raise RefundAllocationError("Importe con más de dos decimales")
    return int(scaled)


def money(value: int) -> Decimal:
    return Decimal(value).scaleb(-2)


@dataclass(frozen=True)
class RefundLine:
    qty: int
    gross_cents: int
    net_cents: int

    def cumulative(self, qty: int) -> int:
        if type(qty) is not int or not 0 <= qty <= self.qty:
            raise RefundAllocationError("Cantidad fuera de cupo")
        unit, remainder = divmod(self.net_cents, self.qty)
        # Cada centavo restante se asigna a una de las primeras unidades.
        return unit * qty + min(qty, remainder)

    def amount_for(self, allocated_qty: int, qty: int) -> int:
        if type(qty) is not int or qty <= 0:
            raise RefundAllocationError("Cantidad inválida")
        return self.cumulative(allocated_qty + qty) - self.cumulative(allocated_qty)


def build_refund_plan(order, items) -> dict[int, RefundLine]:
    """Distribuir el neto de mercancía exactamente, en centavos enteros."""
    subtotal = cents(order.subtotal)
    discount = cents(order.discount_amount if order.discount_amount is not None else 0)
    shipping = cents(order.shipping_amount if order.shipping_amount is not None else 0)
    total = cents(order.total_amount)
    if discount > subtotal or total != subtotal - discount + shipping:
        raise RefundAllocationError("Importes del pedido no conciliables")
    gross = {}
    for item in items:
        if (type(item.id) is not int or item.id <= 0 or item.id in gross
                or type(item.qty) is not int or item.qty <= 0):
            raise RefundAllocationError("Línea de pedido inválida")
        gross[item.id] = (item.qty, cents(item.unit_price) * item.qty)
    if not gross or sum(value[1] for value in gross.values()) != subtotal:
        raise RefundAllocationError("Subtotal diferente a las líneas originales")
    net = subtotal - discount
    if subtotal == 0:
        return {key: RefundLine(qty, line_gross, 0) for key, (qty, line_gross) in gross.items()}
    # Método del mayor residuo: conserva exactamente el neto total y resuelve
    # empates por ID de línea, sin depender del orden de consulta.
    shares = {key: divmod(line_gross * net, subtotal)
              for key, (_, line_gross) in gross.items()}
    missing = net - sum(share[0] for share in shares.values())
    recipients = set(sorted(shares, key=lambda key: (-shares[key][1], key))[:missing])
    return {key: RefundLine(qty, line_gross, shares[key][0] + int(key in recipients))
            for key, (qty, line_gross) in gross.items()}


def validate_refund_ledger(plan: dict[int, RefundLine], cases) -> dict[int, int]:
    """Validar todas las reservas monetarias antiguas y actuales.

    Los importes ya pendientes o registrados no se recalculan ni se corrigen
    silenciosamente. Un caso incompatible exige conciliación manual.
    """
    quantities = {key: 0 for key in plan}
    amounts = {key: 0 for key in plan}
    for case in cases:
        if case.refund_status not in ("pending_external", "externally_recorded"):
            continue
        key = case.order_item_id
        if (key not in plan or case.kind != "return"
                or case.status not in ("received", "closed")
                or (case.status == "closed" and case.refund_status == "pending_external")
                or type(case.qty) is not int or case.qty <= 0):
            raise RefundAllocationError("Caso histórico no conciliable")
        line = plan[key]
        amount = cents(case.refund_amount)
        # Ningún caso puede reclamar más centavos por unidad que los asignables.
        unit, remainder = divmod(line.net_cents, line.qty)
        minimum = unit * case.qty
        maximum = minimum + min(case.qty, remainder)
        if not minimum <= amount <= maximum or amount <= 0:
            raise RefundAllocationError("Reembolso histórico fuera del neto del artículo")
        quantities[key] += case.qty
        amounts[key] += amount
    for key, line in plan.items():
        if amounts[key] != line.cumulative(quantities[key]):
            raise RefundAllocationError("Cupo acumulado no conciliable")
    return quantities



def cumulative_refund_points_delta(earned: int, reversed_points: int, amounts) -> int:
    """Ajustar puntos por múltiplos de 1.000 COP del reembolso acumulado.

    reversed_points es la suma con signo negativo de ajustes documentados.
    Se conserva la política previa (1.000 COP por punto), pero sin perder
    residuos entre casos. No se crean créditos por excesos históricos.
    """
    if (type(earned) is not int or type(reversed_points) is not int
            or earned < 0 or reversed_points > 0):
        raise RefundAllocationError("Movimientos de puntos no conciliables")
    target = min(earned, sum(cents(amount) for amount in amounts) // 100_000)
    return -max(0, target + reversed_points)
