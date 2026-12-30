"""Pruebas puras: sin base de datos, proveedor, red ni credenciales."""
from decimal import Decimal
from random import Random
from types import SimpleNamespace
from unittest import TestCase

from app.services.refund_allocation import (
    RefundAllocationError, build_refund_plan, cents, money, validate_refund_ledger,
)


def order(subtotal, discount, shipping="0.00", total=None):
    subtotal, discount, shipping = map(Decimal, (subtotal, discount, shipping))
    return SimpleNamespace(subtotal=subtotal, discount_amount=discount,
                           shipping_amount=shipping,
                           total_amount=Decimal(total) if total is not None else subtotal - discount + shipping)


def item(item_id, qty, price):
    return SimpleNamespace(id=item_id, qty=qty, unit_price=Decimal(price))


def claim(item_id, qty, amount, refund_status="pending_external", **kwargs):
    data = dict(order_item_id=item_id, qty=qty, refund_amount=Decimal(amount),
                refund_status=refund_status, status="received", kind="return")
    data.update(kwargs)
    return SimpleNamespace(**data)


class TestRefundAllocation(TestCase):
    def test_discount_not_shipping_is_allocated(self):
        plan = build_refund_plan(order("300000", "60000", "15000"),
                                 [item(10, 2, "100000"), item(20, 1, "100000")])
        self.assertEqual(money(plan[10].amount_for(0, 1)), Decimal("80000"))
        self.assertEqual(money(plan[10].net_cents + plan[20].net_cents), Decimal("240000"))

    def test_residual_cent_deterministic_on_line_id(self):
        original = order("0.03", "0.01")
        items = [item(3, 1, "0.01"), item(1, 1, "0.01"), item(2, 1, "0.01")]
        plan = build_refund_plan(original, items)
        self.assertEqual({key: v.net_cents for key, v in plan.items()}, {3: 0, 1: 1, 2: 1})
        self.assertEqual(plan, build_refund_plan(original, reversed(items)))

    def test_partial_returns_conserve_all_cents(self):
        plan = build_refund_plan(order("3.00", "0.02"), [item(7, 3, "1.00")])
        line = plan[7]
        amounts = [line.amount_for(0, 1), line.amount_for(1, 1), line.amount_for(2, 1)]
        self.assertEqual(amounts, [100, 99, 99])
        self.assertEqual(sum(amounts), 298)
        self.assertEqual(line.amount_for(0, 2) + line.amount_for(2, 1), 298)
        self.assertEqual(validate_refund_ledger(plan, [
            claim(7, 1, "1.00", "externally_recorded"), claim(7, 1, "0.99"),
        ]), {7: 2})

    def test_old_unrequested_amount_does_not_reserve_money(self):
        plan = build_refund_plan(order("200", "40"), [item(7, 2, "100")])
        used = validate_refund_ledger(plan, [claim(7, 1, "100", "not_requested")])
        self.assertEqual(money(plan[7].amount_for(used[7], 1)), Decimal("80"))

    def test_historical_pending_or_recorded_excess_is_not_rewritten(self):
        plan = build_refund_plan(order("200", "40"), [item(7, 2, "100")])
        for status in ("pending_external", "externally_recorded"):
            old = claim(7, 1, "100", status)
            with self.subTest(status=status), self.assertRaises(RefundAllocationError):
                validate_refund_ledger(plan, [old])
            self.assertEqual(old.refund_amount, Decimal("100"))
            self.assertEqual(old.refund_status, status)

    def test_line_cap_not_just_order_total(self):
        plan = build_refund_plan(order("300", "60", "20"),
                                 [item(7, 1, "100"), item(8, 1, "200")])
        with self.assertRaises(RefundAllocationError):
            validate_refund_ledger(plan, [claim(7, 1, "100")])

    def test_rejected_invalid_and_overallocated(self):
        plan = build_refund_plan(order("2", "0"), [item(7, 2, "1")])
        for cases in (
            [claim(7, 2, "2"), claim(7, 1, "1")],
            [claim(7, 1, "1", status="rejected")],
            [claim(7, 1, "1", kind="incident")],
            [claim(999, 1, "1")],
            [claim(7, 0, "0")],
            [claim(7, 1, "1", status="closed")],
        ):
            with self.subTest(cases=cases), self.assertRaises(RefundAllocationError):
                validate_refund_ledger(plan, cases)

    def test_exact_no_discount_legacy_compatible(self):
        plan = build_refund_plan(order("20", "0"), [item(7, 2, "10")])
        self.assertEqual(validate_refund_ledger(plan, [claim(7, 1, "10")]), {7: 1})
        self.assertEqual(plan[7].amount_for(1, 1), 1000)

    def test_fully_discounted_and_subcent_residual(self):
        plan = build_refund_plan(order("50", "50", "10"), [item(7, 5, "10")])
        self.assertEqual(plan[7].amount_for(0, 5), 0)
        tiny = build_refund_plan(order("3", "2.99"), [item(7, 3, "1")])[7]
        self.assertEqual([tiny.amount_for(n, 1) for n in range(3)], [1, 0, 0])

    def test_invalid_original_snapshot(self):
        for original, items in (
            (order("10", "11"), [item(7, 1, "10")]),
            (order("10", "1", total="10"), [item(7, 1, "10")]),
            (order("10", "0"), [item(7, 1, "11")]),
            (order("0", "0"), []),
            (order("2", "0"), [item(7, 1, "1"), item(7, 1, "1")]),
            (order("2", "0"), [item(7, 0, "2")]),
        ):
            with self.subTest(original=original, items=items), self.assertRaises(RefundAllocationError):
                build_refund_plan(original, items)
        for value in ("0.001", "-1", "NaN", "Infinity", None):
            with self.subTest(value=value), self.assertRaises(RefundAllocationError):
                cents(value)

    def test_property_random_centavos_quantities_and_splits(self):
        rng = Random(1729)
        for _ in range(1500):
            items = [item(key, rng.randint(1, 40), str(money(rng.randint(1, 100000))))
                     for key in range(1, rng.randint(2, 10))]
            subtotal = sum(cents(x.unit_price) * x.qty for x in items)
            net = rng.randint(0, subtotal)
            plan = build_refund_plan(order(str(money(subtotal)), str(money(subtotal-net)),
                                          str(money(rng.randint(0, 100000)))), items)
            self.assertEqual(sum(line.net_cents for line in plan.values()), net)
            cases = []
            for key, line in plan.items():
                self.assertLessEqual(line.net_cents, line.gross_cents)
                claimed = total = 0
                while claimed < line.qty:
                    qty = rng.randint(1, line.qty - claimed)
                    value = line.amount_for(claimed, qty)
                    self.assertGreaterEqual(value, 0)
                    if value > 0:
                        cases.append(claim(key, qty, str(money(value))))
                    total += value
                    claimed += qty
                self.assertEqual(total, line.net_cents)
            validate_refund_ledger(plan, cases)
