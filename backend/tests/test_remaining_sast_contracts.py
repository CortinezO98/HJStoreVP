"""Isolated source/behavior checks for REM-08.B; no app startup or DB access."""
from __future__ import annotations

import __future__
import ast
from datetime import datetime
from pathlib import Path
import secrets
import string
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import quote, urlsplit, urlunsplit
from xml.etree.ElementTree import Element, SubElement, tostring, fromstring

BACKEND = Path(__file__).resolve().parents[1]
ENDPOINTS = BACKEND / "app/api/v1/endpoints"


def source_tree(name):
    return ast.parse((ENDPOINTS / (name + ".py")).read_text(encoding="utf-8-sig"))


def function_names(tree, names, namespace):
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    if {node.name for node in nodes} != set(names):
        raise AssertionError("Expected endpoint functions not found")
    for node in nodes:
        node.decorator_list = []
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<isolated endpoint>", "exec",
                 flags=__future__.annotations.compiler_flag), namespace)
    return namespace


def literal(node, expected):
    return isinstance(node, ast.Constant) and type(node.value) is type(expected) and node.value == expected


def called(node, name):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name


def dict_entries(node):
    if not isinstance(node, ast.Dict):
        return {}
    return {key.value: value for key, value in zip(node.keys, node.values)
            if isinstance(key, ast.Constant) and isinstance(key.value, str)}


class FixedDatetime:
    @staticmethod
    def now():
        return datetime(2026, 12, 29, 12)


class RemainingSASTContracts(unittest.TestCase):
    def test_physical_reference_uses_secure_randomness_and_preserves_prefix(self):
        tree = source_tree("physical_sales")
        generate = function_names(tree, {"generate_order_number"},
                                  {"secrets": secrets, "string": string,
                                   "datetime": FixedDatetime})["generate_order_number"]
        with patch.object(secrets, "choice", return_value="Z") as choice:
            result = generate()
        self.assertEqual(result, "FIS-20261229-" + "Z" * 16)
        self.assertEqual(choice.call_count, 16)
        alphabet = string.ascii_uppercase + string.digits
        self.assertTrue(all(call.args == (alphabet,) for call in choice.call_args_list))
        self.assertFalse(any(isinstance(n, (ast.Import, ast.ImportFrom)) and
                             any(a.name == "random" for a in n.names) for n in ast.walk(tree)))

    def test_physical_reference_format_and_sample(self):
        generate = function_names(source_tree("physical_sales"), {"generate_order_number"},
                                  {"secrets": secrets, "string": string,
                                   "datetime": FixedDatetime})["generate_order_number"]
        values = [generate() for _ in range(1000)]
        for value in values:
            self.assertRegex(value, r"^FIS-20261229-[A-Z0-9]{16}$")
        # Sample regression, not a mathematical uniqueness guarantee.
        self.assertEqual(len(set(values)), len(values))

    def test_db_unique_reference_constraint_is_preserved(self):
        tree = ast.parse((BACKEND / "app/models/models.py").read_text(encoding="utf-8-sig"))
        order = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Order")
        field = next(node for node in order.body if isinstance(node, ast.AnnAssign)
                     and isinstance(node.target, ast.Name) and node.target.id == "order_number")
        self.assertTrue(called(field.value, "mapped_column"))
        capacity = next(arg for arg in field.value.args if called(arg, "String"))
        self.assertTrue(literal(capacity.args[0], 50))
        kwargs = {kw.arg: kw.value for kw in field.value.keywords}
        self.assertTrue(literal(kwargs.get("unique"), True))
        self.assertTrue(literal(kwargs.get("nullable"), False))

    def test_empty_refresh_token_is_restricted_to_mfa_enrollment(self):
        tree = source_tree("auth")
        login = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "login")
        branches = [n for n in ast.walk(login) if isinstance(n, ast.If) and
                    called(n.test, "admin_mfa_required")]
        self.assertEqual(len(branches), 1)
        branch_nodes = [n for statement in branches[0].body for n in ast.walk(statement)]
        all_literals = [(n, kw.value) for n in ast.walk(tree) if called(n, "TokenResponse")
                        for kw in n.keywords if kw.arg == "refresh_token" and isinstance(kw.value, ast.Constant)
                        and isinstance(kw.value.value, str)]
        self.assertEqual(len(all_literals), 1)
        response, value = all_literals[0]
        self.assertTrue(literal(value, ""))
        self.assertIn(response, branch_nodes)
        self.assertTrue(any(isinstance(n, ast.Return) and n.value is response for n in branch_nodes))
        kw = {k.arg: k.value for k in response.keywords}
        self.assertTrue(literal(kw.get("mfa_setup_required"), True))
        self.assertTrue(called(kw.get("access_token"), "create_access_token"))
        self.assertTrue(any(literal(dict_entries(n).get("type"), "mfa_enrollment") for n in branch_nodes))
        self.assertFalse(any(called(n, "create_refresh_token") for n in branch_nodes))

    def test_register_bearer_literal_is_scheme_not_credential(self):
        tree = source_tree("register")
        rows = [dict_entries(n.value) for n in ast.walk(tree) if isinstance(n, ast.Return)
                and "token_type" in dict_entries(n.value)]
        self.assertEqual(len(rows), 1)
        self.assertTrue(literal(rows[0].get("token_type"), "bearer"))
        self.assertTrue(called(rows[0].get("access_token"), "create_access_token"))
        self.assertTrue(called(rows[0].get("refresh_token"), "create_refresh_token"))

    def test_seo_xml_is_serializer_only(self):
        tree = source_tree("seo")
        xml_imports = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
                       and (n.module or "").startswith("xml")]
        self.assertEqual(len(xml_imports), 1)
        item = xml_imports[0]
        self.assertEqual(item.module, "xml.etree.ElementTree")
        self.assertEqual({(a.name, a.asname) for a in item.names},
                         {("Element", None), ("SubElement", None), ("tostring", None)})
        self.assertFalse(any(isinstance(n, ast.Import) and
                             any(a.name.startswith("xml") for a in n.names) for n in ast.walk(tree)))
        sitemap = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "sitemap")
        permitted = {"Element", "SubElement", "tostring"}
        parents = {child: n for n in ast.walk(tree) for child in ast.iter_child_nodes(n)}
        uses = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id in permitted]
        self.assertTrue(uses)
        sitemap_nodes = set(ast.walk(sitemap))
        self.assertTrue(all(n in sitemap_nodes and isinstance(parents[n], ast.Call)
                            and parents[n].func is n for n in uses))
        forbidden = {"parse", "fromstring", "iterparse", "XML", "XMLParser", "XMLPullParser"}
        self.assertFalse(any((isinstance(n, ast.Name) and n.id in forbidden) or
                             (isinstance(n, ast.Attribute) and n.attr in forbidden)
                             for n in ast.walk(tree)))

    def test_sitemap_serializes_untrusted_slug_as_data(self):
        class Column:
            def is_(self, value):
                return value

        category_slug, product_slug = Column(), Column()
        category = SimpleNamespace(slug=category_slug, updated_at=Column(), active=Column())
        product = SimpleNamespace(slug=product_slug, updated_at=Column(), active=Column(),
                                  parent_product_id=Column())
        bad_slug = 'prueba<&" café'
        updated = datetime(2026, 12, 29)

        class Query:
            def __init__(self, rows):
                self.rows = rows

            def filter(self, *args):
                return self

            def all(self):
                return self.rows

        class DB:
            def query(self, first, *args):
                if first is category_slug:
                    return Query([SimpleNamespace(slug=bad_slug, updated_at=updated)])
                if first is product_slug:
                    return Query([SimpleNamespace(slug=bad_slug, updated_at=updated)])
                raise AssertionError("Unexpected query")

        namespace = {
            "quote": quote, "urlsplit": urlsplit, "urlunsplit": urlunsplit,
            "settings": SimpleNamespace(STORE_PUBLIC_URL="https://shop.example.invalid",
                                        ENVIRONMENT="production"),
            "Element": Element, "SubElement": SubElement, "tostring": tostring,
            "Category": category, "Product": product,
            "Depends": lambda dependency: None, "get_db": None,
            "Response": lambda content, **kwargs: SimpleNamespace(body=content, **kwargs),
        }
        functions = function_names(source_tree("seo"), {"store_origin", "canonical", "product_path", "sitemap"},
                                   namespace)
        result = functions["sitemap"](DB())
        self.assertEqual(result.media_type, "application/xml")
        self.assertNotIn(b"prueba<", result.body)
        # Parsing is confined to locally generated test output (never runtime input).
        root = fromstring(result.body)
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locations = [node.text for node in root.findall("s:url/s:loc", ns)]
        self.assertIn("https://shop.example.invalid/producto/" + quote(bad_slug, safe=""), locations)
        self.assertIn("https://shop.example.invalid/catalogo?categoria=" + quote(bad_slug, safe=""), locations)
        self.assertEqual(len(locations), 4)


if __name__ == "__main__":
    unittest.main()
