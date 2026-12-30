"""Fail-closed security gate for npm audit and pip-audit JSON evidence."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

LEVELS = ("info", "low", "moderate", "high", "critical")


class InvalidAudit(ValueError):
    """Missing, inconsistent, or incomplete audit evidence."""


def need(condition, message):
    if not condition:
        raise InvalidAudit(message)


def canonical_name(name):
    need(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name),
         "Nombre de paquete invalido")
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_inventory(text):
    inventory = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)==([A-Za-z0-9][A-Za-z0-9.!+_-]*)",
                             line.strip())
        need(match is not None, "Inventario Python contiene versiones no exactas")
        name, version = match.groups()
        name = canonical_name(name)
        need(name not in inventory, "Inventario Python contiene un paquete duplicado")
        inventory[name] = version
    need("pip" in inventory and len(inventory) > 1, "Inventario Python vacio o falta pip")
    return inventory


def npm_gate(payload, scanner_code):
    need(isinstance(payload, dict) and payload.get("auditReportVersion") == 2
         and "error" not in payload, "Informe npm invalido o error de herramienta")
    vulnerabilities = payload.get("vulnerabilities")
    metadata = payload.get("metadata")
    need(isinstance(vulnerabilities, dict) and isinstance(metadata, dict),
         "Informe npm incompleto")
    reported = metadata.get("vulnerabilities")
    dependencies = metadata.get("dependencies")
    need(isinstance(reported, dict) and isinstance(dependencies, dict)
         and type(dependencies.get("total")) is int and dependencies["total"] > 0,
         "Inventario npm vacio o metadatos incompletos")
    counts = dict.fromkeys(LEVELS, 0)
    for entry in vulnerabilities.values():
        need(isinstance(entry, dict) and isinstance(entry.get("severity"), str)
             and entry["severity"] in counts, "Severidad npm desconocida")
        counts[entry["severity"]] += 1
    for level, count in counts.items():
        need(type(reported.get(level)) is int and reported[level] == count,
             "Conteos npm inconsistentes")
    need(type(reported.get("total")) is int and reported["total"] == sum(counts.values()),
         "Total npm inconsistente")
    blocking = sum(counts[level] for level in ("moderate", "high", "critical"))
    need(scanner_code == int(blocking > 0), "Codigo de npm audit no concuerda con el informe")
    return blocking, counts


def python_gate(payload, scanner_code, inventory):
    need(isinstance(payload, dict) and "error" not in payload
         and isinstance(payload.get("dependencies"), list),
         "Informe pip-audit invalido o incompleto")
    dependencies = payload["dependencies"]
    need(isinstance(payload.get("fixes"), list) and not payload["fixes"],
         "Informe pip-audit no es una auditoria de solo lectura")
    audited = {}
    findings = 0
    for item in dependencies:
        need(isinstance(item, dict), "Paquete pip-audit invalido")
        name = canonical_name(item.get("name"))
        need("skip_reason" not in item, f"Paquete omitido: {name}")
        need(name not in audited, f"Paquete duplicado: {name}")
        version = item.get("version")
        need(isinstance(version, str) and version, f"Version ausente: {name}")
        audited[name] = version
        issues = item.get("vulns")
        need(isinstance(issues, list), f"Hallazgos invalidos: {name}")
        for issue in issues:
            need(isinstance(issue, dict) and isinstance(issue.get("id"), str)
                 and bool(issue["id"].strip()), f"Identificador de aviso invalido: {name}")
        findings += len(issues)
    # Compare all versions, including pip, and disallow silent skips/omissions.
    need(audited == inventory, "Paquetes/versiones auditados no coinciden con el inventario")
    need(scanner_code == int(findings > 0), "Codigo de pip-audit no concuerda con el informe")
    return findings, len(audited)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=("npm", "python"))
    parser.add_argument("report", type=Path)
    parser.add_argument("--scanner-code", type=int, required=True)
    parser.add_argument("--inventory", type=Path)
    args = parser.parse_args(argv)
    try:
        need(args.scanner_code in (0, 1), "El escaner fallo")
        payload = json.loads(args.report.read_text(encoding="utf-8-sig"))
        if args.kind == "npm":
            need(args.inventory is None, "Inventario Python no corresponde a npm")
            blocking, counts = npm_gate(payload, args.scanner_code)
            print("NPM:", json.dumps(counts, sort_keys=True), "BLOQUEANTES:", blocking)
        else:
            need(args.inventory is not None, "Falta inventario instalado de Python")
            inventory = parse_inventory(args.inventory.read_text(encoding="utf-8-sig"))
            blocking, count = python_gate(payload, args.scanner_code, inventory)
            print(f"PYTHON: {count} paquetes verificados, {blocking} hallazgos, 0 omitidos")
        print("GATE:", "BLOQUEADO" if blocking else "APROBADO")
        return 1 if blocking else 0
    except (InvalidAudit, OSError, ValueError, TypeError) as exc:
        print(f"GATE INCOMPLETO: {exc if isinstance(exc, InvalidAudit) else type(exc).__name__}",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
