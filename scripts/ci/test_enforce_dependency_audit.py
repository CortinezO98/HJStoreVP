import unittest

from enforce_dependency_audit import InvalidAudit, npm_gate, parse_inventory, python_gate


def npm_report(*levels):
    counts = {level: levels.count(level) for level in ("info", "low", "moderate", "high", "critical")}
    return {"auditReportVersion": 2,
            "vulnerabilities": {str(i): {"severity": level} for i, level in enumerate(levels)},
            "metadata": {"vulnerabilities": {**counts, "total": len(levels)},
                         "dependencies": {"total": 10}}}


def python_report(*, issues=()):
    return {"dependencies": [{"name": "pip", "version": "26.2", "vulns": []},
                             {"name": "example-pkg", "version": "1.2.3",
                              "vulns": [{"id": i, "fix_versions": []} for i in issues]}],
            "fixes": []}


class DependencyGateTests(unittest.TestCase):
    def setUp(self):
        self.inventory = parse_inventory("pip==26.2\nExample_Pkg==1.2.3\n")

    def test_npm_clean(self):
        self.assertEqual(npm_gate(npm_report(), 0)[0], 0)

    def test_npm_low_is_reported_but_not_blocking(self):
        blocking, levels = npm_gate(npm_report("info", "low"), 0)
        self.assertEqual(blocking, 0)
        self.assertEqual(levels["low"], 1)

    def test_npm_moderate_high_critical_block(self):
        for level in ("moderate", "high", "critical"):
            with self.subTest(level=level):
                self.assertEqual(npm_gate(npm_report(level), 1)[0], 1)

    def test_npm_scanner_error_or_disagreement(self):
        bad = [({"error": {}}, 1), (npm_report("moderate"), 0), (npm_report(), 1)]
        for payload, code in bad:
            with self.subTest(payload=payload, code=code), self.assertRaises(InvalidAudit):
                npm_gate(payload, code)

    def test_npm_invalid_counts_and_unknown_severity(self):
        payload = npm_report("moderate")
        payload["metadata"]["vulnerabilities"]["total"] = 0
        with self.assertRaises(InvalidAudit):
            npm_gate(payload, 1)
        with self.assertRaises(InvalidAudit):
            npm_gate(npm_report("unknown"), 0)

    def test_python_clean_and_normalized_names(self):
        self.assertEqual(python_gate(python_report(), 0, self.inventory), (0, 2))

    def test_python_unfixed_vulnerability_blocks(self):
        self.assertEqual(python_gate(python_report(issues=("CVE-example",)), 1, self.inventory), (1, 2))

    def test_python_skipped_package_blocks(self):
        report = python_report()
        report["dependencies"][1] = {"name": "example-pkg", "skip_reason": "not found"}
        with self.assertRaises(InvalidAudit):
            python_gate(report, 0, self.inventory)

    def test_python_missing_duplicate_or_wrong_version_blocks(self):
        for change in ("missing", "duplicate", "version"):
            report = python_report()
            if change == "missing":
                report["dependencies"].pop()
            elif change == "duplicate":
                report["dependencies"].append(report["dependencies"][1].copy())
            else:
                report["dependencies"][1]["version"] = "2.0"
            with self.subTest(change=change), self.assertRaises(InvalidAudit):
                python_gate(report, 0, self.inventory)

    def test_python_incoherent_exit_or_incomplete_report(self):
        for payload, code in ((python_report(), 1), (python_report(issues=("CVE-example",)), 0),
                              ({"dependencies": []}, 0)):
            with self.subTest(payload=payload, code=code), self.assertRaises(InvalidAudit):
                python_gate(payload, code, self.inventory)

    def test_invalid_inventory_blocks(self):
        for inventory in ("", "foo==1\n", "pip==26.2\nfoo>=1\n",
                          "pip==26.2\nfoo==1\nFoo==1\n"):
            with self.subTest(inventory=inventory), self.assertRaises(InvalidAudit):
                parse_inventory(inventory)


if __name__ == "__main__":
    unittest.main()
