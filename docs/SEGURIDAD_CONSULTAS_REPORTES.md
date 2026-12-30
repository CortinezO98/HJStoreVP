# Consultas fijas de analítica y reportes financieros (REM-08.A)

El análisis Bandit inicial encontró nueve B608 (severidad media, confianza
baja): tres en analytics y seis en financial_reports. La inspección original
mostró fragmentos SQL construidos internamente y valores enlazados; no
confirmó una inyección explotable. Se elimina la construcción de sentencias
por concatenación e interpolación como endurecimiento preventivo.

- SQL fijo; fechas, sede, categoría y límite son parámetros.
- Los filtros opcionales expresan ausencia mediante NULL y preservan
  límites de fecha inclusivo/exclusivo. Se conservan las validaciones de
  los rangos que ya existían.
- Las consultas por pedidos y por líneas de categoría son sentencias distintas
  para preservar los importes históricos, agrupaciones, descuentos/flete y
  conteos de pedidos originales. No se modifica la política de estados pagados.
- El reporte XLSX mantiene sus columnas, orden y protección de texto frente a
  fórmulas. No hay cambios en rutas, roles ni esquema de datos.
- El test ejecuta las consultas reales extraídas de los endpoints mediante AST
  en una base SQLite en memoria, sin importar ni inicializar la aplicación.
  La certificación con SQLAlchemy usa HJ_SQL_REQUIRE_SQLALCHEMY=1; el modo
  sqlite3 de respaldo no sustituye esa certificación.

La sintaxis y los resultados se verifican con datos sintéticos; antes del
despliegue deben ejecutarse las regresiones integrales y verificar los planes
(EXPLAIN) y tiempos de consultas en MariaDB con datos representativos. Los
predicados opcionales pueden cambiar el plan del optimizador; no se afirma
equivalencia de rendimiento sin una medición real. No se ocultan hallazgos
Bandit ni se modifica una base de datos existente.
