#!/usr/bin/env python3
"""Gate OS de la imagen real linux/amd64 + paridad de inventario Python."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone, date
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tarfile
import uuid

TRIVY = "ghcr.io/aquasecurity/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36"
TRIVY_VERSION = "0.77.0"
DB_REPO = "ghcr.io/aquasecurity/trivy-db:2"
SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")
CONSTRAINTS = Path("backend/requirements-production-constraints.txt")
# Revisar soporte de community antes de la siguiente ventana estable.
# Fuente https://www.alpinelinux.org/releases/
REVIEW_DEADLINE = date(2027, 5, 1)

class AuditError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise AuditError(message)


def run(args, *, capture=False, check=True, timeout=1800):
    return subprocess.run(
        [str(arg) for arg in args], check=check, timeout=timeout,
        encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", value)


def parse_image_metadata(raw):
    # El JSON nativo de Docker puede omitir Config.User en una imagen base
    # que usa el usuario por defecto. No se rebaja la exigencia appuser
    # para la candidata. No se imprime el JSON completo ni Config.Env.
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        raise AuditError("JSON de inspeccion Docker invalido") from None
    require(isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict),
            "Respuesta de inspeccion Docker inesperada")
    obj = data[0]
    config = obj.get("Config")
    root = obj.get("RootFS")
    require(isinstance(config, dict) and isinstance(root, dict),
            "Configuracion o RootFS ausentes")
    digests = obj.get("RepoDigests") or []
    require(isinstance(digests, list) and all(isinstance(x, str) for x in digests),
            "RepoDigests invalido")
    user = config.get("User")
    require(user is None or isinstance(user, str), "Config.User invalido")
    return {"id":obj.get("Id"), "os":obj.get("Os"), "arch":obj.get("Architecture"),
            "layers":root.get("Layers"), "digests":digests, "user":user or ""}


def image_metadata(ref):
    return parse_image_metadata(run(["docker", "image", "inspect", ref], capture=True).stdout)


def db_age(data, now):
    require(isinstance(data, dict) and data.get("Version") == 2,
            "Esquema DB Trivy inesperado")
    values = {}
    for key in ("UpdatedAt", "DownloadedAt", "NextUpdate"):
        value = data.get(key)
        require(isinstance(value, str), "Falta fecha DB Trivy")
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        require(parsed.tzinfo is not None, "Fecha DB sin zona horaria")
        values[key] = parsed
    updated, downloaded = values["UpdatedAt"], values["DownloadedAt"]
    require(-timedelta(minutes=5) <= now - updated <= timedelta(hours=48),
            "DB de vulnerabilidades desactualizada o reloj incorrecto")
    require(-timedelta(minutes=5) <= now - downloaded <= timedelta(hours=2),
            "Descarga DB no corresponde a esta prueba")
    require(values["NextUpdate"] >= updated, "Fechas DB incoherentes")
    return values


def hardened_scanner(network, cache, *, archive=None):
    # Solo la cache temporal (escritura) y el tar de imagen (lectura).
    # No se monta docker.sock, repo, HOME ni configuraciones del usuario.
    args = ["docker", "run", "--rm", "--pull", "never", "--network", network,
            "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--tmpfs", "/tmp:rw,nosuid,nodev", "--workdir", "/tmp",
            "--mount", f"type=bind,source={cache},target=/cache"]
    if archive is not None:
        args += ["--mount", f"type=bind,source={archive},target=/audit/image.tar,readonly"]
    return args + [TRIVY]


def archive_config(archive, tag, layers):
    # No extrae el tar: solo lee JSON de manifest/config y comprueba su hash.
    with tarfile.open(archive, "r:*") as tar:
        def read(name):
            found = [m for m in tar.getmembers() if m.name == name]
            require(len(found) == 1 and found[0].isfile()
                    and 0 < found[0].size <= 8 * 1024 * 1024, "Metadata tar invalida")
            return tar.extractfile(found[0]).read()
        manifest = json.loads(read("manifest.json"))
        require(isinstance(manifest, list), "Manifest tar invalido")
        aliases = {tag, "docker.io/library/" + tag}
        matched = [r for r in manifest if isinstance(r,dict)
                   and isinstance(r.get("RepoTags"),list) and set(r["RepoTags"]) & aliases]
        require(len(matched)==1, "Etiqueta de archivo no identificada")
        name = matched[0].get("Config")
        require(isinstance(name,str) and re.fullmatch(r"(?:blobs/sha256/)?[a-f0-9]{64}(?:\.json)?",name),
                "Ruta de configuracion invalida")
        raw=read(name)
        actual="sha256:"+hashlib.sha256(raw).hexdigest()
        require(actual[7:] in name, "Hash del contenido de config no corresponde al archivo")
        cfg=json.loads(raw)
        require(cfg.get("os")=="linux" and cfg.get("architecture")=="amd64"
                and isinstance(cfg.get("rootfs"),dict) and cfg["rootfs"].get("diff_ids")==layers,
                "Configuracion exportada no corresponde a capas inspeccionadas")
        return actual


def summarize(data, config_id, scanner_code, family):
    require(isinstance(data,dict) and data.get("ArtifactType")=="container_image"
            and type(data.get("SchemaVersion")) is int and data["SchemaVersion"]>=2,
            "Esquema Trivy invalido")
    meta=data.get("Metadata")
    require(isinstance(meta,dict) and meta.get("ImageID")==config_id, "Trivy escaneo otra imagen")
    info=meta.get("OS")
    require(isinstance(info,dict) and info.get("Family")==family
            and isinstance(info.get("Name"),str) and info["Name"], "OS inesperado")
    results=data.get("Results")
    require(isinstance(results,list) and results, "Sin resultados OS")
    packages=set(); vulnerabilities=[]; seen=set()
    for row in results:
        require(isinstance(row,dict) and row.get("Class")=="os-pkgs"
                and row.get("Type")==family, "Resultado fuera de alcance OS")
        pkgs=row.get("Packages")
        require(isinstance(pkgs,list) and pkgs, "Sin inventario")
        for p in pkgs:
            require(isinstance(p,dict) and isinstance(p.get("Name"),str) and p["Name"]
                    and isinstance(p.get("Version"),str) and p["Version"], "Paquete invalido")
            packages.add(p["Name"])
        vulns=row.get("Vulnerabilities", [])
        if vulns is None: vulns=[]
        require(isinstance(vulns,list), "Hallazgos invalidos")
        for v in vulns:
            require(isinstance(v,dict), "Hallazgo invalido")
            id_,pkg,installed=(v.get(k) for k in ("VulnerabilityID","PkgName","InstalledVersion"))
            sev=v.get("Severity"); fix=v.get("FixedVersion") or ""; status=v.get("Status") or ""
            require(all(isinstance(x,str) and x for x in (id_,pkg,installed))
                    and sev in SEVERITIES and isinstance(fix,str) and isinstance(status,str)
                    and pkg in packages, "Metadatos CVE invalidos")
            k=(id_,pkg,installed,sev,fix,status)
            if k not in seen:
                seen.add(k); vulnerabilities.append(k)
    markers={"base-files","libc6","dpkg"} if family=="debian" else {"musl","busybox","alpine-baselayout"}
    require(markers <= packages, "Inventario OS incompleto")
    require(scanner_code in (0,11,12) and (scanner_code==12 or scanner_code==(11 if vulnerabilities else 0)),
            "Codigo del scanner incoherente")
    require(type(info.get("EOSL", False)) is bool and (not info.get("EOSL") or scanner_code==12), "Estado EOSL incoherente")
    return {"family":family,"version":info["Name"],"packages":len(packages),
            "eol":scanner_code==12 or info.get("EOSL") is True,"findings":vulnerabilities}


def scan_image(ref, meta, family, cache, temp):
    # Etiqueta exclusiva para asegurar que docker save registra RepoTags.
    local="hjstorevp-audit-ci-os:"+family+"-"+uuid.uuid4().hex[:12]
    archive=temp/(family+".tar")
    run(["docker","image","tag",ref,local])
    try:
        a=image_metadata(local)
        require(a.get("id")==meta.get("id") and a.get("layers")==meta.get("layers"),
                "Etiqueta temporal no corresponde a la base oficial")
        run(["docker","image","save","--output",archive,local])
        config_id=archive_config(archive,local,meta["layers"])
        require(image_metadata(local).get("id")==meta.get("id"), "Base cambio durante exportacion")
        print("ARCHIVE_CONFIG_ID="+config_id, flush=True)
        result=run(hardened_scanner("none",cache,archive=archive)+
                   ["image","--cache-dir","/cache","--input","/audit/image.tar",
                    "--skip-db-update","--skip-java-db-update","--skip-check-update","--offline-scan",
                    "--disable-telemetry","--no-progress","--scanners","vuln","--pkg-types","os",
                    "--ignorefile","/dev/null","--list-all-pkgs","--severity",",".join(SEVERITIES),
                    "--format","json","--exit-code","11","--exit-on-eol","12"],
                   capture=True,check=False,timeout=900)
        print(result.stderr.strip(),flush=True)
        print("CODIGO_TRIVY="+str(result.returncode),flush=True)
        data=summarize(json.loads(result.stdout),config_id,result.returncode,family)
        cnt=Counter(v[3] for v in data["findings"])
        print(json.dumps({"familia":family,"version":data["version"],"paquetes":data["packages"],
                          "eol":data["eol"],"total":len(data["findings"]),
                          "severidades":{s:cnt[s] for s in SEVERITIES},
                          "con_version_corregida":sum(bool(v[4]) for v in data["findings"])},
                         ensure_ascii=True),flush=True)
        for cve,pkg,installed,sev,fix,status in sorted(data["findings"],key=lambda r:(SEVERITIES.index(r[3]),r[1],r[0])):
            print(json.dumps({"id":cve,"package":pkg,"installed":installed,"severity":sev,
                              "fixed":fix or "SIN_VERSION_CORREGIDA_REPORTADA","status":status},ensure_ascii=True))
        return data
    finally:
        # Elimina exclusivamente la etiqueta temporal propia; la referencia candidata se conserva.
        if image_metadata(ref).get("id")==meta.get("id") and image_metadata(local).get("id")==meta.get("id"):
            run(["docker","image","rm",local],capture=True)
        if archive.exists():
            archive.unlink()


PIN = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9][A-Za-z0-9.!+_-]*)")


def parse_pins(text, comments=False):
    out = {}
    for line in text.splitlines():
        line = (line.split("#", 1)[0] if comments else line).strip()
        if not line:
            continue
        match = PIN.fullmatch(line)
        require(match is not None, "Inventario contiene una version no exacta")
        name, version = match.groups()
        canonical = re.sub(r"[-_.]+", "-", name).lower()
        require(canonical not in out, "Paquete duplicado")
        out[canonical] = version
    require("pip" in out and len(out) >= 20, "Inventario Python incompleto")
    return out


def verify_inventory(raw, expected):
    installed = parse_pins(raw)
    if installed != expected:
        missing = sorted(expected.keys() - installed.keys())
        extra = sorted(installed.keys() - expected.keys())
        changed = sorted(k for k in installed.keys() & expected.keys() if installed[k] != expected[k])
        raise AuditError(f"Inventario distinto de constraints: faltan={missing}; extras={extra}; versiones={changed}")
    print(f"PARIDAD_PYTHON={len(installed)} paquetes exactos (incluido pip)", flush=True)
    return len(installed)


def check_support(version, today):
    require(re.fullmatch(r"3\.25(?:\.\d+)+", version) is not None,
            "Rama Alpine distinta de la evaluada; revisar politica de soporte")
    require(today < REVIEW_DEADLINE, "Revision obligatoria del soporte Alpine vencida")


def verify_candidate(ref, meta, pins):
    require(meta["os"] == "linux" and meta["arch"] == "amd64" and meta["user"] == "appuser"
            and digest(meta["id"]) and isinstance(meta["layers"], list) and meta["layers"]
            and all(digest(x) for x in meta["layers"]), "Imagen/plataforma/usuario incorrectos")
    cmd = ["docker","run","--rm","--pull","never","--network","none","--read-only",
           "--cap-drop","ALL","--security-opt","no-new-privileges",
           "--tmpfs","/tmp:rw,nosuid,nodev","--entrypoint","python",ref]
    probe = "import os; assert (os.getuid(),os.getgid())==(10001,10001); from pathlib import Path; print(Path('/etc/alpine-release').read_text().strip())"
    version = run(cmd+["-B","-c",probe],capture=True).stdout.strip()
    check_support(version, datetime.now(timezone.utc).date())
    print("ALPINE_RUNTIME="+version,flush=True)
    run(cmd+["-m","pip","check"])
    verify_inventory(run(cmd+["-m","pip","list","--disable-pip-version-check","--format=freeze"],capture=True).stdout,pins)
    return version


def audit(ref, expected_id=None):
    meta=image_metadata(ref)
    require(expected_id is None or meta["id"] == expected_id, "No corresponde a la candidata indicada")
    print("IMAGE_LOCAL_ID="+str(meta["id"]),flush=True)
    version=verify_candidate(ref,meta,parse_pins(CONSTRAINTS.read_text(encoding="utf-8-sig"),comments=True))
    with tempfile.TemporaryDirectory(prefix="HJSTOREVP_OS_GATE_") as tmp:
        temp=Path(tmp).resolve();cache=temp/"cache";cache.mkdir()
        run(["docker","pull",TRIVY],timeout=900)
        out=run(hardened_scanner("bridge",cache)+["--version"],capture=True).stdout
        require(re.search(r"(?m)^Version:\s*"+re.escape(TRIVY_VERSION)+r"\s*$",out),"Version Trivy inesperada")
        run(hardened_scanner("bridge",cache)+["image","--cache-dir","/cache",
            "--db-repository",DB_REPO,"--download-db-only","--disable-telemetry","--no-progress"],timeout=900)
        dbfile=cache/"db"/"metadata.json"
        require(dbfile.is_file() and (cache/"db"/"trivy.db").is_file(),"DB no descargada")
        dates=db_age(json.loads(dbfile.read_text(encoding="utf-8")),datetime.now(timezone.utc))
        print("DB_UPDATED_UTC="+dates["UpdatedAt"].isoformat(),flush=True)
        data=scan_image(ref,meta,"alpine",cache,temp)
    require(data["version"]==version, "OS de reporte distinto del runtime")
    require(image_metadata(ref)["id"]==meta["id"], "Candidata cambio durante validacion")
    blocked=bool(data["findings"] or data["eol"])
    print("GATE_OS="+("BLOQUEADO" if blocked else "APROBADO"),flush=True)
    return int(blocked)


def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--image")
    group.add_argument("--inventory",type=Path)
    parser.add_argument("--expected-id")
    args=parser.parse_args()
    try:
        if args.inventory:
            require(args.expected_id is None,"Opcion de imagen con inventario")
            verify_inventory(args.inventory.read_text(encoding="utf-8-sig"),
                             parse_pins(CONSTRAINTS.read_text(encoding="utf-8-sig"),comments=True))
            return 0
        return audit(args.image,args.expected_id)
    except (AuditError,subprocess.SubprocessError,OSError,ValueError,TypeError,KeyError,tarfile.TarError) as exc:
        # No publicar el JSON nativo de Docker ni configuraciones de entorno.
        print("GATE INCOMPLETO: "+(str(exc) if isinstance(exc,AuditError) else type(exc).__name__),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
