# Control bloqueante SAST

Job: `Bandit - control SAST`. Ejecuta Bandit 1.9.4 en un entorno de
herramientas separado de la aplicación. Escanea `backend/app`,
`backend/alembic` y `backend/scripts`, con reglas de stock y
`--ignore-nosec`. No se usa baseline de exclusiones, filtros de severidad,
`--exit-zero` ni desactivacion de reglas.

El gate verifica:

- Los siete contratos de regresión REM-08.B y un control positivo B101
  sintético, no ejecutado, con comentario nosec que no debe suprimirse.
- La cobertura exacta de los archivos Python de los tres directorios,
  ausencia de errores, pruebas omitidas y métricas incoherentes.
- El código de salida real de Bandit y la correspondencia de su informe
  con los resultados individuales.
- La clasificación individual de tres falsos positivos documentados
  en `SEGURIDAD_ALERTAS_SAST_RESTANTES.md`: B106 enrolamiento MFA, B105
  metadato Bearer y B405 serializador del sitemap. Deben coincidir con
  la ruta, regla, severidad, confianza, contexto AST y línea del nodo
  concreto. B105/B106 exigen también el mensaje exacto del escáner.
  No se acepta más de una aparición por cada regla revisada.

Cada hallazgo aparece con identificador, severidad, confianza, ruta,
línea y decisión. No se imprime ni se sube JSON crudo, que puede incluir
código o secretos. Cualquier otro hallazgo, incluso LOW, bloquea.

El código 0 del gate indica revisión aprobada (no necesariamente cero
hallazgos brutos). Código 1: hallazgos bloqueantes; 2: análisis incompleto,
contrato alterado o error técnico. Una refactorización legítima de los
contratos exige actualizar sus pruebas y revisar la clasificación;
no se relajan automáticamente las reglas.

Ejecución local desde la raíz, con Python de un venv que tiene Bandit 1.9.4:

```text
python -B -m unittest discover -s scripts/ci -p test_verify_sast_findings.py -v
python -B scripts/ci/verify_sast_findings.py
```

Configurar el job como check requerido de main antes de permitir
fusiones. El workflow no realiza despliegues. El alcance corresponde al
Python productivo y migraciones/scripts auditados; no certifica JavaScript,
contenedores, dependencias, autorización dinámica ni pruebas de seguridad
en ejecución. Las auditorías complementarias permanecen obligatorias.

Referencia de opciones CLI y formato del escáner:
https://bandit.readthedocs.io/en/latest/man/bandit.html
https://bandit.readthedocs.io/en/latest/formatters/json.html
