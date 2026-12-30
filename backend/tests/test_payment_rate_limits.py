"""Pruebas aisladas de cuotas: sin dependencias externas, .env, DB ni red."""
import asyncio
import ast
import hashlib
import hmac
import importlib.util
import sys
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent


def load_source(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FakePaymentRedis = load_source("_payment_fake", HERE / "payment_limit_fake.py").FakePaymentRedis


class HTTPException(Exception):
    def __init__(self, status_code, detail, headers=None):
        self.status_code, self.detail, self.headers = status_code, detail, headers


class RedisError(Exception):
    pass


class TestPaymentRateLimits(unittest.TestCase):
    def setUp(self):
        self.fake = FakePaymentRedis()
        self.settings = types.SimpleNamespace(ENVIRONMENT="production", AUTH_RATE_LIMIT_ENABLED=False)
        auth = types.ModuleType("app.services.auth_protection")
        auth._client = lambda: self.fake
        auth._key = lambda purpose, value: purpose + ":" + hmac.new(
            b"fictitious-test-key", value.encode(), hashlib.sha256
        ).hexdigest()
        config = types.ModuleType("app.core.config")
        config.settings = self.settings
        fastapi = types.ModuleType("fastapi")
        fastapi.HTTPException = HTTPException
        redis = types.ModuleType("redis.exceptions")
        redis.RedisError = RedisError
        concurrency = types.ModuleType("starlette.concurrency")
        async def run_in_threadpool(fn, *args):
            return fn(*args)
        concurrency.run_in_threadpool = run_in_threadpool
        with patch.dict(sys.modules, {
            "app.services.auth_protection": auth, "app.core.config": config,
            "fastapi": fastapi, "redis.exceptions": redis, "starlette.concurrency": concurrency,
        }):
            self.limits = load_source("_payment_limits", HERE.parent / "app/services/payment_limits.py")

    def reserve(self, provider, operation, identity):
        return self.limits._reserve(provider, operation, identity)

    def blocked(self, provider, operation, identity, status=429):
        with self.assertRaises(HTTPException) as exc:
            self.reserve(provider, operation, identity)
        self.assertEqual(exc.exception.status_code, status)
        self.assertEqual(exc.exception.headers["Retry-After"], "60")

    def test_user_quota_and_fixed_expiry(self):
        for _ in range(10):
            self.reserve("wompi", "customer", 42)
        before = dict(self.fake.counts)
        self.fake.now = 59
        self.blocked("wompi", "customer", 42)
        self.assertEqual(self.fake.counts, before)
        self.reserve("wompi", "customer", 43)
        self.fake.now = 60
        self.reserve("wompi", "customer", 42)

    def test_distributed_customers_cannot_exceed_shared_budget(self):
        for actor in range(30):
            self.reserve("wompi", "customer", actor)
        before = dict(self.fake.counts)
        self.blocked("wompi", "customer", 1000)
        self.assertEqual(self.fake.counts, before)
        # Reservas independientes: clientes no agotan administración ni webhooks.
        self.reserve("wompi", "admin", 1000)
        self.reserve("wompi", "webhook", "TX-1")
        self.reserve("wompi", "checkout", 1000)

    def test_concurrent_requests_reserve_only_available_capacity(self):
        def attempt(actor):
            try:
                self.reserve("wompi", "customer", actor)
                return True
            except HTTPException as exc:
                self.assertEqual(exc.status_code, 429)
                return False
        with ThreadPoolExecutor(max_workers=12) as pool:
            self.assertEqual(sum(pool.map(attempt, range(100))), 30)

    def test_addi_reserves_two_remote_calls_before_operation(self):
        for actor in range(10):
            self.reserve("addi", "initiate", actor)
        before = dict(self.fake.counts)
        self.blocked("addi", "initiate", 100)
        self.assertEqual(self.fake.counts, before)
        self.assertIn(20, before.values())
        self.reserve("addi", "webhook", "TX-1")
        self.assertIn(2, self.fake.counts.values())
        self.reserve("sistecreditos", "initiate", 100)

    def test_signed_replays_limited_per_transaction(self):
        for _ in range(8):
            self.reserve("wompi", "webhook", "TX-replayed")
        self.blocked("wompi", "webhook", "TX-replayed")
        self.reserve("wompi", "webhook", "TX-other")
        self.assertFalse(any("TX-replayed" in key for key in self.fake.counts))

    def test_global_webhook_budget_even_with_many_transaction_ids(self):
        for n in range(60):
            self.reserve("wompi", "webhook", f"TX-{n}")
        self.blocked("wompi", "webhook", "TX-new")
        self.reserve("wompi", "admin", 1)

    def test_admin_routes_share_budget_by_actor(self):
        # Ambas rutas utilizan la misma política "admin".
        for _ in range(30):
            self.reserve("wompi", "admin", 5)
        self.blocked("wompi", "admin", 5)
        self.blocked("wompi", "admin", 6)

    def test_redis_failure_blocks_even_if_auth_limits_disabled(self):
        self.limits._client = Mock(side_effect=RedisError("offline"))
        for env in ("development", "test", "staging", "production"):
            self.settings.ENVIRONMENT = env
            self.blocked("wompi", "customer", 1, 503)
            self.blocked("addi", "initiate", 1, 503)
            self.blocked("wompi", "webhook", "TX-1", 503)

    def test_environment_namespaces_independent(self):
        self.settings.ENVIRONMENT = "test"
        for _ in range(10):
            self.reserve("wompi", "customer", 1)
        self.blocked("wompi", "customer", 1)
        self.settings.ENVIRONMENT = "production"
        self.reserve("wompi", "customer", 1)

    def test_malformed_redis_result_fails_closed(self):
        self.fake.eval = Mock(return_value=None)
        self.blocked("wompi", "customer", 1, 503)

    def test_invalid_policy_and_identity_never_access_redis(self):
        for args in (("demo", "customer", 1), ("wompi", "customer", ""),
                     ("wompi", "webhook", "x"*181), ("wompi", "customer", True)):
            with self.assertRaises(ValueError):
                self.reserve(*args)
        self.assertEqual(self.fake.evaluations, 0)

    def test_known_router_calls_have_quota_before_provider(self):
        wanted = {
            "initiate_payment": {"build_checkout_url", "build_sistecreditos_url", "create_addi_application"},
            "wompi_webhook": {"get_wompi_transaction"},
            "reconcile_wompi": {"get_wompi_transaction"},
            "admin_reconcile_wompi": {"get_wompi_transaction"},
            "_credit_webhook": {"fetch"},
            "verify_wompi_order_read_only": {"get_wompi_transaction"},
        }
        base = HERE.parent / "app/api/v1/endpoints"
        for path in (base / "payments.py", base / "commerce_operations.py"):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            for fn in tree.body:
                if not isinstance(fn, ast.AsyncFunctionDef) or fn.name not in wanted:
                    continue
                calls = sorted((node.lineno, node.func.id) for node in ast.walk(fn)
                               if isinstance(node, ast.Call) and isinstance(node.func, ast.Name))
                # Cada llamada de proveedor observada exige una cuota previa propia.
                quota_lines = [line for line, name in calls if name == "reserve_payment_quota"]
                targets = [(line, name) for line, name in calls if name in wanted[fn.name]]
                self.assertEqual({name for _, name in targets}, wanted.pop(fn.name))
                self.assertEqual(len(quota_lines), len(targets))
                for quota, (target, _) in zip(quota_lines, targets):
                    self.assertLess(quota, target)
                if fn.name == "initiate_payment":
                    marker = next(node.lineno for node in ast.walk(fn)
                                  if isinstance(node, ast.Assign)
                                  and any(isinstance(t, ast.Name) and t.id == "attempt_marker"
                                          for t in node.targets))
                    self.assertLess(quota_lines[-1], marker)
                if fn.name in ("wompi_webhook", "_credit_webhook"):
                    signature = "verify_wompi_sig" if fn.name == "wompi_webhook" else "verify"
                    self.assertLess(next(line for line, name in calls if name == signature), quota_lines[0])
        self.assertEqual(wanted, {})

    def test_async_entry_point_reserves_capacity(self):
        asyncio.run(self.limits.reserve_payment_quota("wompi", "customer", 1))
        self.assertEqual(self.fake.evaluations, 1)
        self.assertEqual(sorted(self.fake.counts.values()), [1, 1])


if __name__ == "__main__":
    unittest.main()
