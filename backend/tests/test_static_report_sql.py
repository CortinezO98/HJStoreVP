"""Regression tests for the real SQL in the two endpoints, in memory.

The AST loader excludes router/app initialization and DB configuration.
If SQLAlchemy is installed it executes the TextClause through SQLAlchemy;
the local fallback exercises the same literal SQL with sqlite3. Neither
path accesses an existing database. The production-candidate run requires
SQLAlchemy explicitly through HJ_SQL_REQUIRE_SQLALCHEMY=1.
"""
import __future__
import ast
from datetime import date, datetime, time, timedelta
from io import BytesIO
import itertools
import os
from pathlib import Path
import re
import sqlite3
from types import SimpleNamespace
import unittest

from fastapi import HTTPException
from openpyxl import load_workbook

try:
    from sqlalchemy import create_engine, text
except ImportError:
    create_engine = None
    def text(sql):
        return sql


BACKEND = Path(__file__).resolve().parents[1]
ENDPOINTS = BACKEND / "app/api/v1/endpoints"
DAY = date(2026, 12, 24)


class FixedDatetime(datetime):
    @classmethod
    def utcnow(cls):
        return datetime(2026, 12, 29, 12, 0)

    @classmethod
    def combine(cls, day, clock):
        return datetime.combine(day, clock)


def load_endpoint(name, source=None):
    path = ENDPOINTS / f"{name}.py"
    tree = ast.parse(path.read_text(encoding="utf-8-sig") if source is None else source)
    nodes = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            node.decorator_list = []
            nodes.append(node)
        elif isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id in ("NOTE", "PAID")
            for target in node.targets
        ):
            nodes.append(node)
    namespace = {
        "date": date, "datetime": FixedDatetime, "time": time, "timedelta": timedelta,
        "BytesIO": BytesIO, "HTTPException": HTTPException, "text": text,
        "Query": lambda default=None, **kwargs: default,
        "Depends": lambda dependency: None, "get_db": None, "require_admin": None,
        "StreamingResponse": lambda buf, **kw: SimpleNamespace(body=buf, **kw),
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec",
                 flags=__future__.annotations.compiler_flag), namespace)
    return namespace


class CursorResult:
    def __init__(self, cursor):
        self.rows = cursor.fetchall()

    def fetchall(self):
        return self.rows

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None

    def __iter__(self):
        return iter(self.rows)


class FixtureDB:
    def __init__(self):
        self.raw = sqlite3.connect(":memory:")
        self.raw.row_factory = sqlite3.Row
        self.raw.executescript("""
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY, order_number TEXT, paid_at TEXT, status TEXT,
                channel TEXT, total_amount NUMERIC, total_cost NUMERIC, location_id INTEGER
            );
            CREATE TABLE order_items (
                id INTEGER PRIMARY KEY, order_id INTEGER, product_id INTEGER,
                product_name TEXT, product_sku TEXT, qty INTEGER,
                unit_price NUMERIC, cost_price NUMERIC, margin_pct NUMERIC
            );
            CREATE TABLE products (id INTEGER PRIMARY KEY, category_id INTEGER);
            CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE locations (id INTEGER PRIMARY KEY, name TEXT);
            INSERT INTO categories VALUES (10,'Gorras'),(20,'Bolsos');
            INSERT INTO products VALUES (1,10),(2,20);
            INSERT INTO locations VALUES (1,'Sede A'),(2,'Sede B');
        """)
        self.raw.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?)", [
            (1, "P-1", "2026-12-24 00:00:00", "PAID", "web", 125, 55, None),
            (2, "P-2", "2026-12-24 23:59:59", "refunded", "physical", 70, 30, 1),
            (3, "P-3", "2026-12-24 12:00:00", "pending", "physical", 999, 100, 1),
            (4, "P-4", "2026-12-25 00:00:00", "delivered", "web", 200, 100, None),
            (5, "P-5", None, "paid", "web", 999, 500, None),
            (6, "P-6", "2026-11-10 12:00:00", "shipped", "web", 50, 25, None),
            (7, "P-7", "2025-12-10 12:00:00", "preparing", "physical", 90, 50, 2),
            (8, "P-8", "2026-12-24 11:30:00", "cancelled", "web", 999, 100, None),
            (9, "P-9", "2026-12-24 12:00:00", "paid", "web", 12, 2, None),
        ])
        self.raw.executemany("INSERT INTO order_items VALUES (?,?,?,?,?,?,?,?,?)", [
            (1, 1, 1, "Gorra", "G-1", 2, 40, 20, 50),
            (2, 1, 2, "Bolso", "B-2", 1, 30, 15, 50),
            (3, 2, 1, "Gorra", "G-1", 1, 40, 20, 50),
            (4, 2, 99, "=Nombre de prueba", "X-99", 1, 30, 10, 66),
            (5, 3, 1, "Gorra", "G-1", 99, 40, 20, 50),
            (6, 4, 2, "Bolso", "B-2", 4, 50, 25, 50),
            (7, 5, 1, "Gorra", "G-1", 99, 40, 20, 50),
            (8, 6, 1, "Gorra", "G-1", 1, 50, 25, 50),
            (9, 7, 2, "Bolso", "B-2", 3, 30, 15, 50),
            (10, 8, 1, "Gorra", "G-1", 99, 40, 20, 50),
        ])
        self.raw.commit()
        self.calls = []
        self.engine = create_engine("sqlite://", creator=lambda: self.raw) if create_engine else None
        self.connection = self.engine.connect() if self.engine else None

    def execute(self, statement, params=None):
        sql = str(statement)
        params = dict(params or {})
        if set(re.findall(r":([A-Za-z_][A-Za-z0-9_]*)", sql)) != set(params):
            raise AssertionError("SQL and bound parameter names differ")
        self.calls.append((sql, params))
        if self.connection is not None:
            return self.connection.execute(statement, params)
        values = {
            k: v.isoformat(sep=" ") if isinstance(v, datetime)
            else v.isoformat() if isinstance(v, date) else v
            for k, v in params.items()
        }
        return CursorResult(self.raw.execute(sql, values))

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.engine.dispose()
        else:
            self.raw.close()


class StaticReportSQLTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("HJ_SQL_REQUIRE_SQLALCHEMY") == "1" and create_engine is None:
            raise RuntimeError("SQLAlchemy requerido para esta certificacion")
        print("Motor de prueba: " + ("SQLAlchemy / SQLite memoria" if create_engine else "sqlite3 memoria (fallback)"))

    def setUp(self):
        self.db = FixtureDB()
        self.addCleanup(self.db.close)
        self.analytics = load_endpoint("analytics")
        self.finance = load_endpoint("financial_reports")

    def test_top_products_paid_date_limit_and_units(self):
        result = self.analytics["top_products"](10, DAY, DAY, self.db)
        by_id = {r["product_id"]: r for r in result}
        self.assertEqual(set(by_id), {1, 2, 99})
        self.assertEqual((by_id[1]["units_sold"], by_id[1]["total_revenue"], by_id[1]["gross_profit"]),
                         (3, 120, 60))
        self.assertEqual(len(self.analytics["top_products"](1, DAY, DAY, self.db)), 1)

    def test_open_ended_date_filters(self):
        top = self.analytics["top_products"]
        above = {r["product_id"]: r for r in top(50, DAY, None, self.db)}
        below = {r["product_id"]: r for r in top(50, None, DAY, self.db)}
        self.assertEqual(above[2]["total_revenue"], 230)
        self.assertEqual(below[1]["total_revenue"], 170)

    def test_sales_by_location_keeps_web_and_physical(self):
        result = {r["channel"]: r for r in self.analytics["sales_by_location"](DAY, DAY, self.db)}
        self.assertEqual((result["web"]["total_sales"], result["web"]["total_cost"], result["web"]["orders_count"]),
                         (137, 57, 2))
        self.assertEqual((result["physical"]["total_sales"], result["physical"]["total_cost"]), (70, 30))

    def test_accounting_totals_not_duplicated_by_lines(self):
        summary = self.analytics["accounting_summary"](DAY, DAY, None, None, self.db)
        self.assertEqual((summary["totalRevenue"], summary["totalCost"], summary["grossProfit"]), (207, 87, 120))
        self.assertEqual((summary["webOrders"], summary["physicalOrders"]), (2, 1))

    def test_accounting_combined_category_and_location(self):
        summary = self.analytics["accounting_summary"](DAY, DAY, 1, 10, self.db)
        self.assertEqual((summary["totalRevenue"], summary["totalCost"], summary["physicalOrders"]), (40, 20, 1))
        self.assertEqual(summary["webOrders"], 0)
        self.assertEqual(summary["category_basis"], "current_product_category")

    def test_finance_channel_summary_and_line_details(self):
        report = self.finance["_aggregate"](self.db, DAY, DAY, None, None)
        summary = report["summary"]
        self.assertEqual((summary["revenue"], summary["cost"], summary["orders"]), (207, 87, 3))
        self.assertEqual(sum(r["revenue"] for r in report["products"]), 180)
        self.assertEqual(sum(r["cost"] for r in report["products"]), 85)
        self.assertIn(None, {r["category_id"] for r in report["categories"]})
        self.assertEqual([r["revenue"] for r in report["comparison"]["periods"]], [407, 50, 90])

    def test_finance_category_and_comparisons(self):
        report = self.finance["_aggregate"](self.db, DAY, DAY, None, 10)
        self.assertEqual((report["summary"]["revenue"], report["summary"]["cost"], report["summary"]["orders"]),
                         (120, 60, 2))
        self.assertEqual([r["revenue"] for r in report["comparison"]["periods"]], [120, 50, 0])
        self.assertIsNone(report["comparison"]["vs_same_month_previous_year_pct"])
        location_report = self.finance["_aggregate"](self.db, DAY, DAY, 1, 10)
        self.assertEqual(location_report["summary"]["revenue"], 40)

    def test_empty_result_and_invalid_date_range(self):
        report = self.finance["_aggregate"](self.db, DAY, DAY, 987, None)
        self.assertEqual(report["summary"]["orders"], 0)
        self.assertEqual(report["summary"]["revenue"], 0)
        self.assertEqual(report["products"], [])
        for func, args in ((self.finance["_aggregate"], (self.db, DAY, DAY - timedelta(days=1), None, None)),
                           (self.analytics["accounting_summary"], (DAY, DAY - timedelta(days=1), None, None, self.db))):
            with self.assertRaises(HTTPException) as error:
                func(*args)
            self.assertEqual(error.exception.status_code, 422)

    def test_sql_structure_is_fixed_for_filter_values(self):
        agg = self.finance["_aggregate"]
        for category in (None, 10):
            shapes = []
            for start, end, loc in ((None, None, None), (DAY, DAY, 1), (DAY, None, 2)):
                self.db.calls.clear()
                agg(self.db, start, end, loc, category)
                shapes.append([sql for sql, _ in self.db.calls])
            self.assertTrue(all(shape == shapes[0] for shape in shapes))
        self.db.calls.clear()
        value = "value-not-sql"
        result = agg(self.db, DAY, DAY, value, None)
        self.assertEqual(result["summary"]["orders"], 0)
        self.assertTrue(any(value in params.values() for _, params in self.db.calls))
        self.assertTrue(all(value not in sql for sql, _ in self.db.calls))
        for name in ("top_products", "sales_by_location", "accounting_summary"):
            func = self.analytics[name]
            shapes = []
            for start, end in itertools.product((None, DAY), repeat=2):
                self.db.calls.clear()
                args = ((10, start, end, self.db) if name == "top_products" else
                        (start, end, self.db) if name == "sales_by_location" else
                        (start, end, 1, 10, self.db))
                func(*args)
                shapes.append([sql for sql, _ in self.db.calls])
            self.assertTrue(all(shape == shapes[0] for shape in shapes))

    def test_excel_detail_filters_and_text_escaping(self):
        response = self.finance["export_excel"](DAY, DAY, None, None, self.db)
        wb = load_workbook(response.body, read_only=True)
        self.addCleanup(wb.close)
        detail = list(wb["Detalle ventas 1"].values)
        self.assertEqual(len(detail), 5)
        self.assertEqual({row[0] for row in detail[1:]}, {"P-1", "P-2"})
        self.assertIn("'=Nombre de prueba", {row[5] for row in detail[1:]})
        filtered = self.finance["export_excel"](DAY, DAY, 1, 10, self.db)
        book = load_workbook(filtered.body, read_only=True)
        self.addCleanup(book.close)
        rows = list(book["Detalle ventas 1"].values)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], "P-2")

    def test_no_formatted_sql_in_reports(self):
        for file in ("analytics.py", "financial_reports.py"):
            tree = ast.parse((ENDPOINTS / file).read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                if isinstance(node, ast.JoinedStr):
                    fragments = " ".join(v.value for v in node.values
                                         if isinstance(v, ast.Constant) and isinstance(v.value, str))
                    self.assertNotRegex(fragments.upper(), r"\b(SELECT|WHERE|JOIN|GROUP BY|ORDER BY)\b")


if __name__ == "__main__":
    unittest.main()
