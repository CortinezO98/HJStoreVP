#!/usr/bin/env python3
"""Gate SAST: scan completo y clasificación estricta de REM-08.B."""
from __future__ import annotations

import ast
from collections import Counter
from importlib.metadata import version
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SCOPES = ("backend/app", "backend/alembic", "backend/scripts")
RULES = {
    "B106": ("backend/app/api/v1/endpoints/auth.py", "MEDIUM",
             "hardcoded_password_funcarg", "Possible hardcoded password: ''"),
    "B105": ("backend/app/api/v1/endpoints/register.py", "MEDIUM",
             "hardcoded_password_string", "Possible hardcoded password: 'bearer'"),
    "B405": ("backend/app/api/v1/endpoints/seo.py", "HIGH", "blacklist", None),
}
LEVELS = ("LOW", "MEDIUM", "HIGH", "UNDEFINED")
METRIC_KEYS = tuple(f"{prefix}.{level}" for prefix in ("SEVERITY", "CONFIDENCE")
                    for level in LEVELS) + ("loc", "nosec", "skipped_tests")


class GateError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise GateError(message)


def inventory(root):
    result = set()
    for scope in SCOPES:
        directory = root / scope
        require(directory.is_dir() and not directory.is_symlink(), "Falta directorio SAST")
        files = list(directory.rglob("*.py"))
        require(files, "Directorio SAST sin archivos Python")
        for file in files:
            require(file.is_file() and not file.is_symlink()
                    and file.resolve().is_relative_to(root), "Archivo SAST no regular")
            result.add(file.relative_to(root).as_posix())
    return result


def normalized_filename(value, expected):
    require(isinstance(value, str), "Ruta SAST invalida")
    name = value.replace("\\", "/")
    if name.startswith("./"):
        name = name[2:]
    require(name in expected, "Ruta SAST fuera del inventario")
    return name


def literal(node, value):
    return isinstance(node, ast.Constant) and type(node.value) is type(value) and node.value == value


def called(node, name):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name


def entries(node):
    if not isinstance(node, ast.Dict):
        return {}
    return {k.value: v for k, v in zip(node.keys, node.values)
            if isinstance(k, ast.Constant) and isinstance(k.value, str)}


def reviewed_lines(root):
    """Localiza UN nodo exacto por regla. Las pruebas de contexto REM-08.B
    tambien se ejecutan antes del escaneo (no se aceptan por ruta/ID solos).
    """
    def tree(rule):
        return ast.parse((root / RULES[rule][0]).read_text(encoding="utf-8-sig"))

    auth = tree("B106")
    refresh = [(call, kw.value) for call in ast.walk(auth) if called(call, "TokenResponse")
               for kw in call.keywords if kw.arg == "refresh_token"
               and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str)]
    require(len(refresh) == 1 and literal(refresh[0][1], ""), "Contrato MFA modificado")
    response, value = refresh[0]
    keywords = {kw.arg: kw.value for kw in response.keywords}
    require(literal(keywords.get("mfa_setup_required"), True)
            and called(keywords.get("access_token"), "create_access_token"),
            "Contrato MFA modificado")
    login = [n for n in auth.body if isinstance(n, ast.FunctionDef) and n.name == "login"]
    require(len(login) == 1, "Contrato login modificado")
    branches = [n for n in ast.walk(login[0]) if isinstance(n, ast.If)
                and called(n.test, "admin_mfa_required")]
    require(len(branches) == 1, "Contrato MFA modificado")
    body = [n for statement in branches[0].body for n in ast.walk(statement)]
    require(any(isinstance(n, ast.Return) and n.value is response for n in body)
            and any(literal(entries(n).get("type"), "mfa_enrollment") for n in body)
            and not any(called(n, "create_refresh_token") for n in body),
            "Contrato MFA modificado")

    register = tree("B105")
    returns = [entries(n.value) for n in ast.walk(register)
               if isinstance(n, ast.Return) and "token_type" in entries(n.value)]
    require(len(returns) == 1, "Contrato Bearer modificado")
    values = returns[0]
    require(literal(values.get("token_type"), "bearer")
            and called(values.get("access_token"), "create_access_token")
            and called(values.get("refresh_token"), "create_refresh_token"),
            "Contrato Bearer modificado")

    seo = tree("B405")
    imports = [n for n in ast.walk(seo) if isinstance(n, ast.ImportFrom)
               and (n.module or "").startswith("xml")]
    require(len(imports) == 1 and imports[0].module == "xml.etree.ElementTree"
            and {(a.name, a.asname) for a in imports[0].names}
            == {("Element", None), ("SubElement", None), ("tostring", None)}
            and len(imports[0].names) == 3, "Contrato XML modificado")
    require(not any(isinstance(n, ast.Import) and any(a.name.startswith("xml") for a in n.names)
                    for n in ast.walk(seo)), "Contrato XML modificado")
    sitemap = [n for n in seo.body if isinstance(n, ast.FunctionDef) and n.name == "sitemap"]
    require(len(sitemap) == 1, "Contrato sitemap modificado")
    sitemap_nodes = set(ast.walk(sitemap[0]))
    parents = {child: n for n in ast.walk(seo) for child in ast.iter_child_nodes(n)}
    uses = [n for n in ast.walk(seo) if isinstance(n, ast.Name)
            and n.id in {"Element", "SubElement", "tostring"}]
    require(uses and all(n in sitemap_nodes and isinstance(parents[n], ast.Call)
                         and parents[n].func is n for n in uses), "Uso XML modificado")
    forbidden = {"parse", "fromstring", "iterparse", "XML", "XMLParser", "XMLPullParser"}
    require(not any((isinstance(n, ast.Name) and n.id in forbidden)
                    or (isinstance(n, ast.Attribute) and n.attr in forbidden)
                    for n in ast.walk(seo)), "Uso de XML modificado")
    return {"B106": value.lineno, "B105": values["token_type"].lineno,
            "B405": imports[0].lineno}


def validate(root, report, scanner_code):
    require(isinstance(report, dict) and report.get("errors") == [],
            "Bandit reporta errores o JSON invalido")
    results = report.get("results")
    raw_metrics = report.get("metrics")
    require(isinstance(results, list) and isinstance(raw_metrics, dict),
            "Informe SAST incompleto")
    require(type(scanner_code) is int and scanner_code == (1 if results else 0),
            "Codigo de Bandit incoherente o fallo del escaner")
    expected = inventory(root)
    metrics = {}
    for filename, row in raw_metrics.items():
        name = filename if filename == "_totals" else normalized_filename(filename, expected)
        require(name not in metrics and isinstance(row, dict), "Metricas duplicadas o invalidas")
        require(all(type(row.get(k)) is int and row[k] >= 0 for k in METRIC_KEYS),
                "Metricas SAST incompletas")
        require(row["nosec"] == 0 and row["skipped_tests"] == 0,
                "Bandit omitio controles")
        metrics[name] = row
    require(set(metrics) == expected | {"_totals"}, "Cobertura SAST incompleta")
    total = metrics["_totals"]
    require(total["loc"] > 0, "Escaneo SAST sin contenido")
    for key in METRIC_KEYS:
        require(total[key] == sum(metrics[name][key] for name in expected),
                "Metricas SAST inconsistentes")

    counts = Counter()
    sanitized = []
    for row in results:
        require(isinstance(row, dict), "Hallazgo SAST invalido")
        name = normalized_filename(row.get("filename"), expected)
        rule, line = row.get("test_id"), row.get("line_number")
        severity, confidence = row.get("issue_severity"), row.get("issue_confidence")
        require(isinstance(rule, str) and re.fullmatch(r"B[0-9]{3}", rule)
                and type(line) is int and line > 0
                and severity in LEVELS and confidence in LEVELS, "Hallazgo SAST invalido")
        require(isinstance(row.get("test_name"), str) and isinstance(row.get("issue_text"), str),
                "Hallazgo SAST incompleto")
        counts[name, "SEVERITY." + severity] += 1
        counts[name, "CONFIDENCE." + confidence] += 1
        sanitized.append((name, rule, line, severity, confidence, row))
    for name in expected:
        for key in METRIC_KEYS[:-3]:
            require(counts[name, key] == metrics[name][key], "Resultados SAST inconsistentes")

    lines = reviewed_lines(root)
    classified = []
    used = set()
    for name, rule, line, severity, confidence, row in sanitized:
        known = RULES.get(rule)
        accepted = bool(known and rule not in used and severity == "LOW"
                        and (name, confidence, row["test_name"]) == known[:3]
                        and (known[3] is None or row["issue_text"] == known[3])
                        and line == lines[rule])
        if accepted:
            used.add(rule)
        classified.append((name, rule, line, severity, confidence, accepted))
    return classified, len(expected), total["loc"]


def scan_bandit(ini, output, targets):
    scan = subprocess.run(
        [sys.executable, "-B", "-m", "bandit", "--ini", str(ini),
         "--ignore-nosec", "-r", *targets, "-f", "json", "-o", str(output)],
        cwd=ROOT, capture_output=True, timeout=300,
    )
    require(output.is_file(), "Bandit no produjo informe")
    return scan.returncode, json.loads(output.read_text(encoding="utf-8-sig"))


def main():
    try:
        require(version("bandit") == "1.9.4", "Version de Bandit no certificada")
        # Los siete contratos verifican tambien el contexto y comportamiento.
        # No publicar el contenido de fallos (podria contener valores sensibles).
        proof = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", "backend/tests",
             "-p", "test_remaining_sast_contracts.py", "-v"],
            cwd=ROOT, capture_output=True, timeout=120,
        )
        require(proof.returncode == 0, "Fallo de pruebas de contratos REM-08.B")
        print("Contratos REM-08.B: aprobados")
        with tempfile.TemporaryDirectory(prefix="hj-sast-") as tmp:
            ini = Path(tmp) / "bandit.ini"
            output = Path(tmp) / "scan.json"
            ini.write_text("[bandit]\n", encoding="utf-8")
            # Fuente de control no ejecutada, fuera del repositorio, con nosec
            # intencional: debe detectar la regla aun con el comentario.
            positive = Path(tmp) / "positive_control.py"
            positive.write_text("assert True  # nosec B101\n", encoding="utf-8")
            positive_code, positive_report = scan_bandit(
                ini, Path(tmp) / "positive.json", [str(positive)])
            require(positive_code == 1 and positive_report.get("errors") == []
                    and any(row.get("test_id") == "B101"
                            for row in positive_report.get("results", [])),
                    "Fallo del control positivo Bandit")
            print("Control positivo B101 con nosec: detectado")
            scanner_code, report = scan_bandit(ini, output, SCOPES)
            classified, files, loc = validate(ROOT, report, scanner_code)
        print(f"Bandit 1.9.4: codigo bruto {scanner_code}, {files} archivos, {loc} lineas")
        for name, rule, line, severity, confidence, accepted in classified:
            print(f"{rule} {severity}/{confidence} {json.dumps(name)}:{line} "
                  + ("FALSO POSITIVO VERIFICADO" if accepted else "BLOQUEANTE"))
        approved = sum(row[-1] for row in classified)
        unresolved = len(classified) - approved
        print(f"Hallazgos brutos: {len(classified)} | Clasificados: {approved} | Bloqueantes: {unresolved}")
        return int(unresolved > 0)
    except GateError as exc:
        print(f"ERROR SAST: {exc}")
    except Exception as exc:
        # No imprimir excepciones arbitrarias del escaner ni JSON crudo.
        print(f"ERROR SAST: {type(exc).__name__}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
