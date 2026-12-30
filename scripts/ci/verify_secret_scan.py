#!/usr/bin/env python3
"""Gate de secretos: copia actual y versiones de archivos posteriores a la auditoria."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import secrets
import shutil
import string
import subprocess
import tempfile

BASELINE = "26f54c1ef725c36afbe19d0a1b71c9f6c4711d22"
IMAGE = "ghcr.io/gitleaks/gitleaks@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f"
REPO = Path(__file__).resolve().parents[2]


class ScanError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise ScanError(message)


def git(repo, *args):
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, timeout=120
    )
    require(result.returncode == 0, "Git no pudo completar una operación de auditoría.")
    return result.stdout


def names(data):
    return sorted(set(part.decode("utf-8") for part in data.split(b"\0") if part))


def safe_relative(name):
    path = Path(name)
    require(not path.is_absolute() and not path.drive and ".." not in path.parts
            and ".git" not in path.parts and path.parts,
            "Ruta Git inesperada; escaneo incompleto.")
    return path


def export_worktree(repo, target):
    count = 0
    for name in names(git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")):
        rel = safe_relative(name)
        source = repo / rel
        require(not any(p.is_symlink() for p in (source, *source.parents)
                        if p != repo and p.is_relative_to(repo)),
                "Enlace simbólico en alcance; revisar manualmente.")
        if not source.exists():
            # A tracked file can have been removed in the working copy.
            continue
        require(source.is_file(), "Archivo no regular o submódulo; escaneo incompleto.")
        require(source.resolve().is_relative_to(repo.resolve()), "Ruta fuera del repositorio.")
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        count += 1
    require(count > 0, "Copia actual vacía; escaneo incompleto.")
    return count


def export_history(repo, baseline, target):
    require(git(repo, "rev-parse", "--is-shallow-repository").strip() == b"false",
            "Se necesita el historial completo de Git.")
    git(repo, "merge-base", "--is-ancestor", baseline, "HEAD")
    commits = git(repo, "rev-list", f"{baseline}..HEAD").decode("ascii").splitlines()
    seen = set()
    count = 0
    for commit in commits:
        changed = names(git(repo, "diff-tree", "--root", "--no-commit-id", "-r", "-m",
                            "--no-renames", "--diff-filter=AMT", "--name-only", "-z", commit))
        for name in changed:
            rel = safe_relative(name)
            blob = git(repo, "rev-parse", f"{commit}:{name}").strip()
            key = (name, blob)
            if key in seen:
                continue
            seen.add(key)
            # Read immutable Git blobs, not working files or references.
            content = git(repo, "cat-file", "blob", blob.decode("ascii"))
            dest = target / commit / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
            count += 1
    return len(commits), count


def scan(directory, policy, reports, label):
    report = reports / f"{label}.json"
    cmd = [
        "docker", "run", "--rm", "--pull", "never", "--network", "none",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--mount", f"type=bind,source={directory},target=/scan,readonly",
        "--mount", f"type=bind,source={policy},target=/policy,readonly",
        "--mount", f"type=bind,source={reports},target=/result",
        IMAGE, "dir", "/scan", "--config", "/policy/gitleaks.toml",
        "--gitleaks-ignore-path", "/policy/.gitleaksignore",
        "--ignore-gitleaks-allow", "--redact=100", "--no-banner", "--no-color",
        "--report-format", "json", "--report-path", f"/result/{label}.json",
        "--exit-code", "23",
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=300)
    require(result.returncode in (0, 23), f"{label}: fallo del escáner (código {result.returncode}).")
    logs = (result.stdout + result.stderr).lower()
    require(not any(marker in logs for marker in (b" err ", b" ftl ", b"fatal:", b"error:")),
            f"{label}: error interno del escáner; no se certifica.")
    require(report.is_file(), f"{label}: falta reporte del escáner.")
    findings = json.loads(report.read_text(encoding="utf-8-sig"))
    require(isinstance(findings, list) and all(isinstance(f, dict) for f in findings),
            f"{label}: reporte inválido.")
    require(bool(findings) == (result.returncode == 23), f"{label}: resultado incoherente.")
    print(f"{label}: {len(findings)} hallazgo(s)", flush=True)
    # Nunca imprimir ni publicar Secret, Match, contenido ni logs del escáner.
    if label != "control":
        for finding in findings:
            print(json.dumps({k: finding.get(k) for k in ("RuleID", "File", "StartLine")},
                             ensure_ascii=True))
    return len(findings)


def run_scan():
    require(git(REPO, "rev-parse", "--show-toplevel").decode("utf-8").strip().replace("\\", "/").casefold()
            == REPO.as_posix().casefold(), "Ejecutar desde el repositorio HJStoreVP.")
    with tempfile.TemporaryDirectory(prefix="HJSTOREVP_SECRET_SCAN_") as temp:
        root = Path(temp)
        current, history, control, policy, reports = (
            root / name for name in ("current", "history", "control", "policy", "reports")
        )
        for path in (current, history, control, policy, reports):
            path.mkdir()
        (policy / "gitleaks.toml").write_text("[extend]\nuseDefault = true\n", encoding="utf-8")
        (policy / ".gitleaksignore").write_text("", encoding="utf-8")
        # Credencial totalmente sintética, generada en memoria. Nunca se publica.
        fake = "gh" + "p_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
        (control / "synthetic.txt").write_text(f"token = {fake}\n", encoding="utf-8")
        require(scan(control, policy, reports, "control") > 0, "Control positivo no detectado.")
        print("Control positivo: OK")
        print(f"BASELINE_AUDITADA={BASELINE}")
        print("Archivos de copia actual:", export_worktree(REPO, current))
        commits, files = export_history(REPO, BASELINE, history)
        print(f"Commits posteriores a la baseline: {commits}; versiones de archivos: {files}")
        current_count = scan(current, policy, reports, "copia-actual")
        history_count = scan(history, policy, reports, "historial-nuevo") if files else 0
        print(f"TOTAL_ALERTAS={current_count + history_count}")
        return 23 if current_count or history_count else 0


def self_test():
    # Git temporal: el secreto de ejemplo se agrega y se elimina en otro commit.
    with tempfile.TemporaryDirectory(prefix="HJSTOREVP_SECRET_TEST_") as temp:
        root = Path(temp)
        repo = root / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        git(repo, "config", "user.name", "Test")
        git(repo, "config", "user.email", "test@example.invalid")
        git(repo, "config", "commit.gpgsign", "false")
        hooks = root / "empty-hooks"
        hooks.mkdir()
        git(repo, "config", "core.hooksPath", str(hooks))
        (repo / "sample.txt").write_text("baseline", encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "baseline")
        base = git(repo, "rev-parse", "HEAD").decode().strip()
        (repo / "sample.txt").write_text("synthetic-placeholder", encoding="utf-8")
        git(repo, "commit", "-qam", "add")
        (repo / "sample.txt").write_text("clean", encoding="utf-8")
        git(repo, "commit", "-qam", "remove")
        (repo / "untracked.txt").write_text("new", encoding="utf-8")
        current, history = root / "current", root / "history"
        current.mkdir()
        history.mkdir()
        assert export_worktree(repo, current) == 2
        assert (current / "sample.txt").read_text() == "clean"
        assert (current / "untracked.txt").is_file()
        commits, count = export_history(repo, base, history)
        assert (commits, count) == (2, 2)
        assert {p.read_text() for p in history.glob("*/sample.txt")} == {"synthetic-placeholder", "clean"}
        try:
            safe_relative("../outside")
        except ScanError:
            pass
        else:
            raise AssertionError("Ruta peligrosa aceptada")
    print("Autoprueba de exportación y detección de historial intermedio: OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args()
    try:
        if options.self_test:
            self_test()
        else:
            raise SystemExit(run_scan())
    except (ScanError, OSError, ValueError, subprocess.TimeoutExpired, AssertionError) as exc:
        # No tracebacks ni contenido de procesos/archivos potencialmente sensibles.
        print("AUDITORIA INCOMPLETA:", str(exc) if isinstance(exc, ScanError) else type(exc).__name__)
        raise SystemExit(2)
