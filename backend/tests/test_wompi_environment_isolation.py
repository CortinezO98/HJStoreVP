"""Pruebas aisladas de la política Wompi, sin .env, DB, Redis ni red."""
import hashlib
import importlib.util
import itertools
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock, patch

BACKEND = Path(__file__).resolve().parents[1]


def load_source(name, path):
    spec = importlib.util.spec_from_file_location(name, BACKEND / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestWompiEnvironmentIsolation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = types.SimpleNamespace()
        self.configure("test", "sandbox", False)
        self.httpx = types.ModuleType("httpx")
        self.httpx.AsyncClient = Mock(side_effect=AssertionError("Solicitud externa prohibida"))
        config = types.ModuleType("app.core.config")
        config.settings = self.settings
        self.config = config
        with patch.dict(sys.modules, {"app.core.config": config, "httpx": self.httpx}):
            self.wompi = load_source("_wompi_env_test", "app/services/wompi.py")

    def configure(self, application, provider, live):
        s = self.settings
        s.ENVIRONMENT = application
        s.WOMPI_ENV = provider
        s.WOMPI_ALLOW_LIVE_PAYMENTS = live
        prefix = "prod" if provider == "production" else "test"
        s.WOMPI_PUBLIC_KEY = f"pub_{prefix}_" + "p" * 20
        s.WOMPI_PRIVATE_KEY = f"prv_{prefix}_" + "q" * 20
        s.WOMPI_INTEGRITY_SECRET = f"{prefix}_integrity_" + "i" * 20
        s.WOMPI_EVENTS_SECRET = f"{prefix}_events_" + "e" * 20

    def event(self, environment):
        event = {
            "environment": environment,
            "event": "transaction.updated",
            "timestamp": 1234567890,
            "data": {"transaction": {"id": "TX-1"}},
            "signature": {"properties": ["transaction.id"]},
        }
        message = "TX-11234567890" + self.settings.WOMPI_EVENTS_SECRET
        event["signature"]["checksum"] = hashlib.sha256(message.encode()).hexdigest()
        return event

    def test_environment_matrix(self):
        for app, provider, live in itertools.product(
            ("development", "test", "staging", "production", "unknown"),
            ("sandbox", "production", "unknown"),
            (False, True),
        ):
            expected = (
                app in ("development", "test", "staging")
                and provider == "sandbox" and not live
            ) or (app == "production" and provider == "production" and live)
            self.configure(app, provider, live)
            with self.subTest(app=app, provider=provider, live=live):
                self.assertEqual(self.wompi.wompi_enabled(), expected)

    def test_missing_or_cross_environment_credentials(self):
        for app, provider, live in (("test", "sandbox", False), ("production", "production", True)):
            for name in ("WOMPI_PUBLIC_KEY", "WOMPI_PRIVATE_KEY",
                         "WOMPI_INTEGRITY_SECRET", "WOMPI_EVENTS_SECRET"):
                for value in (None, "", "invalid", "pub_test_" + "x" * 20
                              if provider == "production" else "pub_prod_" + "x" * 20):
                    with self.subTest(app=app, field=name, missing=not value):
                        self.configure(app, provider, live)
                        setattr(self.settings, name, value)
                        self.assertFalse(self.wompi.wompi_enabled())

    def test_event_environment_is_checked_even_with_valid_checksum(self):
        for app, provider, live, correct, wrong in (
            ("test", "sandbox", False, "test", "prod"),
            ("production", "production", True, "prod", "test"),
        ):
            self.configure(app, provider, live)
            self.assertTrue(self.wompi.verify_webhook_signature(self.event(correct)))
            self.assertFalse(self.wompi.verify_webhook_signature(self.event(wrong)))
            missing = self.event(correct)
            del missing["environment"]
            self.assertFalse(self.wompi.verify_webhook_signature(missing))

    def test_sandbox_checkout_disabled_in_production(self):
        self.configure("production", "sandbox", False)
        with self.assertRaises(ValueError):
            self.wompi.build_checkout_url("WEB-1", 1000, "test@example.invalid",
                                          "Prueba", "https://store.example.invalid")
        self.assertFalse(self.wompi.verify_webhook_signature(self.event("test")))

    def test_live_checkout_requires_https(self):
        self.configure("production", "production", True)
        with self.assertRaises(ValueError):
            self.wompi.build_checkout_url("WEB-1", 1000, "test@example.invalid",
                                          "Prueba", "http://localhost:5173")
        self.assertIn("pub_prod_", self.wompi.build_checkout_url(
            "WEB-1", 1000, "test@example.invalid", "Prueba", "https://store.example.invalid"))

    async def test_disabled_queries_never_create_http_client(self):
        for app, provider, live in (
            ("production", "sandbox", False),
            ("production", "production", False),
            ("test", "production", True),
            ("staging", "production", True),
            ("test", "sandbox", True),
        ):
            self.configure(app, provider, live)
            with self.assertRaises(ValueError):
                await self.wompi.get_transaction("TX-1")
        self.httpx.AsyncClient.assert_not_called()

    async def test_query_uses_only_endpoint_for_configured_environment(self):
        for app, provider, live in (("staging", "sandbox", False), ("production", "production", True)):
            self.configure(app, provider, live)
            response = Mock()
            response.json.return_value = {"data": {"id": "TX-1"}}
            client = types.SimpleNamespace(get=AsyncMock(return_value=response))
            # Mock el gestor asíncrono y la respuesta; no se usa un cliente real.
            manager = MagicMock()
            manager.__aenter__.return_value = client
            manager.__aexit__.return_value = False
            self.httpx.AsyncClient = Mock(return_value=manager)
            self.assertEqual(await self.wompi.get_transaction("TX-1"), {"id": "TX-1"})
            client.get.assert_awaited_once_with(
                f"https://{provider}.wompi.co/v1/transactions/TX-1",
                headers={"Authorization": f"Bearer {self.settings.WOMPI_PRIVATE_KEY}"},
            )

    def test_integrations_overview_uses_same_guard(self):
        # Ejecutar el código real de overview sin importar FastAPI ni la DB.
        fastapi = types.ModuleType("fastapi")
        fastapi.APIRouter = lambda **_: types.SimpleNamespace(
            get=lambda *a, **kw: lambda fn: fn)
        fastapi.Depends = lambda fn: None
        deps = types.ModuleType("app.core.deps")
        deps.require_admin = lambda: None
        credito = types.ModuleType("app.services.credito")
        credito.addi_enabled = credito.sistecreditos_enabled = lambda: False
        for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "EMAILS_FROM"):
            setattr(self.settings, name, "")
        modules = {
            "fastapi": fastapi, "app.core.config": self.config,
            "app.core.deps": deps, "app.services.credito": credito,
            "app.services.wompi": self.wompi,
        }
        with patch.dict(sys.modules, modules):
            integrations = load_source("_integrations_env_test", "app/api/v1/endpoints/integrations.py")
        for app, provider, live in (
            ("production", "sandbox", False), ("production", "production", True),
            ("test", "sandbox", False), ("test", "production", True),
        ):
            self.configure(app, provider, live)
            wompi = next(x for x in integrations.overview()["integrations"] if x["key"] == "wompi")
            self.assertEqual(wompi["status"] == "habilitado_por_configuracion",
                             self.wompi.wompi_enabled())
            self.assertNotIn(self.settings.WOMPI_PRIVATE_KEY, str(wompi))
        self.configure("production", "production", True)
        self.settings.WOMPI_EVENTS_SECRET = "invalid"
        self.assertEqual(integrations.overview()["integrations"][0]["status"], "pendiente_configuracion")


if __name__ == "__main__":
    unittest.main()
