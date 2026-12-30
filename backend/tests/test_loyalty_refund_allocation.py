"""Regresiones aritméticas de fidelización, sin red ni BD."""
from random import Random
from unittest import TestCase

from app.services.refund_allocation import (
    RefundAllocationError, cumulative_refund_points_delta, money,
)


class TestCumulativeRefundPoints(TestCase):
    def test_two_small_refunds_reach_one_point(self):
        self.assertEqual(cumulative_refund_points_delta(1, 0, ["600"]), 0)
        self.assertEqual(cumulative_refund_points_delta(1, 0, ["600", "600"]), -1)
        self.assertEqual(cumulative_refund_points_delta(1, -1, ["600", "600"]), 0)

    def test_catches_up_historical_rounding_without_rewriting_events(self):
        self.assertEqual(cumulative_refund_points_delta(5, -1, ["1500", "600", "1000"]), -2)

    def test_caps_at_earned_and_does_not_compensate_overreversal(self):
        self.assertEqual(cumulative_refund_points_delta(2, -1, ["9000"]), -1)
        self.assertEqual(cumulative_refund_points_delta(2, -4, ["9000"]), 0)
        self.assertEqual(cumulative_refund_points_delta(0, 0, ["9000"]), 0)

    def test_exact_centavos_near_threshold(self):
        self.assertEqual(cumulative_refund_points_delta(1, 0, ["999.99"]), 0)
        self.assertEqual(cumulative_refund_points_delta(1, 0, ["999.99", "0.01"]), -1)

    def test_invalid_movements(self):
        for earned, reversed_points, amounts in (
            (-1, 0, ["1000"]), (1, 1, ["1000"]), (1, 0, ["-1"]),
            (1, 0, ["0.001"]), (1, 0, [None]),
        ):
            with self.assertRaises(RefundAllocationError):
                cumulative_refund_points_delta(earned, reversed_points, amounts)

    def test_random_splits_match_unsplit_total(self):
        rng = Random(403)
        for _ in range(1000):
            amounts = [money(rng.randint(0, 500_000)) for _ in range(rng.randint(1, 20))]
            earned = rng.randint(0, 50)
            reversed_points = 0
            for index in range(len(amounts)):
                delta = cumulative_refund_points_delta(earned, reversed_points, amounts[:index + 1])
                self.assertLessEqual(delta, 0)
                reversed_points += delta
            self.assertEqual(reversed_points, cumulative_refund_points_delta(earned, 0, amounts))
            self.assertGreaterEqual(reversed_points, -earned)
