"""Regresiones aisladas del gate; informes sinteticos, sin DB ni red."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from verify_sast_findings import GateError, METRIC_KEYS, RULES, inventory, reviewed_lines, validate


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.write(RULES["B106"][0], """def login(user):
    if admin_mfa_required(user):
        extra = {"type": "mfa_enrollment"}
        return TokenResponse(access_token=create_access_token(user.id, extra=extra),
                             refresh_token="", mfa_setup_required=True)
""")
        self.write(RULES["B105"][0], """def register(user):
    return {"access_token": create_access_token(user.id),
            "refresh_token": create_refresh_token(user.id), "token_type": "bearer"}
""")
        self.write(RULES["B405"][0], """from xml.etree.ElementTree import Element, SubElement, tostring
def sitemap():
    root = Element("urlset")
    SubElement(root, "url")
    return tostring(root)
""")
        self.write("backend/alembic/env.py", "# migration")
        self.write("backend/scripts/worker.py", "# worker")
        self.lines = reviewed_lines(self.root)
        self.rows = [self.known(rule) for rule in RULES]

    def write(self, file, data):
        path = self.root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf-8")

    def change(self, rule, old, new):
        file = self.root / RULES[rule][0]
        self.write(RULES[rule][0], file.read_text(encoding="utf-8").replace(old, new))

    def known(self, rule):
        name, confidence, test, message = RULES[rule]
        return {"filename": name.replace("/", "\\"), "test_id": rule,
                "test_name": test, "issue_text": message or "XML import",
                "line_number": self.lines[rule], "issue_severity": "LOW",
                "issue_confidence": confidence}

    def report(self, rows):
        metrics = {name: dict.fromkeys(METRIC_KEYS, 0) for name in inventory(self.root)}
        for row in metrics.values():
            row["loc"] = 3
        for row in rows:
            metric = metrics[row["filename"].replace("\\", "/")]
            metric["SEVERITY." + row["issue_severity"]] += 1
            metric["CONFIDENCE." + row["issue_confidence"]] += 1
        totals = Counter()
        for row in metrics.values():
            totals.update(row)
        metrics["_totals"] = dict(totals)
        return {"errors": [], "metrics": metrics, "results": rows}

    def result(self, rows):
        classified, files, loc = validate(self.root, self.report(rows), int(bool(rows)))
        self.assertEqual(files, 5)
        self.assertGreater(loc, 0)
        return [row[-1] for row in classified]

    def test_three_reviewed_findings_visible_and_accepted(self):
        self.assertEqual(self.result(self.rows), [True] * 3)

    def test_empty_report_if_coverage_and_contracts_pass(self):
        self.assertEqual(self.result([]), [])

    def test_new_low_severity_blocks(self):
        extra = dict(self.rows[0], test_id="B311")
        self.assertEqual(self.result([*self.rows, extra]), [True, True, True, False])

    def test_same_rule_different_file_blocks(self):
        finding = dict(self.rows[0], filename="backend/scripts/worker.py")
        self.assertEqual(self.result([finding]), [False])

    def test_same_rule_different_line_blocks(self):
        finding = dict(self.rows[0], line_number=self.lines["B106"] + 1)
        self.assertEqual(self.result([finding]), [False])

    def test_severity_confidence_test_name_and_text_must_match(self):
        for field, value in (("issue_severity", "HIGH"), ("issue_confidence", "LOW"),
                             ("test_name", "different"), ("issue_text", "changed")):
            with self.subTest(field=field):
                self.assertEqual(self.result([dict(self.rows[0], **{field: value})]), [False])

    def test_duplicate_cannot_be_accepted_twice(self):
        self.assertEqual(self.result([self.rows[0], deepcopy(self.rows[0])]), [True, False])

    def test_mfa_literal_change_blocks(self):
        self.change("B106", 'refresh_token=""', 'refresh_token="changed"')
        with self.assertRaises(GateError):
            self.result(self.rows)

    def test_mfa_guard_change_blocks(self):
        self.change("B106", "admin_mfa_required(user)", "user")
        with self.assertRaises(GateError):
            self.result(self.rows)

    def test_register_returns_generated_tokens(self):
        self.change("B105", "create_refresh_token(user.id)", 'None')
        with self.assertRaises(GateError):
            self.result(self.rows)

    def test_xml_parser_or_alias_blocks(self):
        self.change("B405", "SubElement, tostring", "SubElement, tostring, parse")
        with self.assertRaises(GateError):
            self.result(self.rows)

    def test_xml_used_outside_sitemap_blocks(self):
        self.change("B405", "def sitemap():", 'root2 = Element("extra")\ndef sitemap():')
        with self.assertRaises(GateError):
            self.result(self.rows)

    def test_missing_file_metrics_blocks(self):
        report = self.report(self.rows)
        del report["metrics"]["backend/scripts/worker.py"]
        with self.assertRaises(GateError):
            validate(self.root, report, 1)

    def test_scanner_errors_and_invalid_json_blocks(self):
        report = self.report(self.rows)
        for invalid in (None, {}, dict(report, errors=[{}]), dict(report, results=None)):
            with self.subTest(invalid=type(invalid)):
                with self.assertRaises(GateError):
                    validate(self.root, invalid, 1)

    def test_exit_code_mismatch_blocks(self):
        for wrong in (0, 2, -1):
            with self.subTest(wrong=wrong):
                with self.assertRaises(GateError):
                    validate(self.root, self.report(self.rows), wrong)

    def test_omissions_and_inconsistent_totals_block(self):
        for key in ("nosec", "skipped_tests", "SEVERITY.LOW"):
            report = self.report(self.rows)
            report["metrics"]["_totals"][key] += 1
            with self.subTest(key=key):
                with self.assertRaises(GateError):
                    validate(self.root, report, 1)

    def test_inconsistent_file_counts_block(self):
        report = self.report(self.rows)
        name = RULES["B106"][0]
        report["metrics"][name]["SEVERITY.LOW"] += 1
        report["metrics"]["_totals"]["SEVERITY.LOW"] += 1
        with self.assertRaises(GateError):
            validate(self.root, report, 1)

    def test_unknown_path_blocks(self):
        report = self.report(self.rows)
        report["results"][0]["filename"] = "../external.py"
        with self.assertRaises(GateError):
            validate(self.root, report, 1)


if __name__ == "__main__":
    unittest.main()
