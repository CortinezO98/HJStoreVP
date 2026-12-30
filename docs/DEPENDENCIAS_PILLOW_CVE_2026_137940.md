# REM-06.A — Mitigación de CVE-2026-137940 (Pillow)

Fecha de revisión: 2026-12-29. La base de avisos de GitHub/OSV declara afectada
Pillow 13.0.0 y no identifica una versión publicada corregida al momento de esta
revisión. PyPI lista 13.0.0 como última versión consultada.

La vulnerabilidad afecta a operaciones enteras explícitas en ImageMath de
Pillow. El procesamiento de imágenes de catálogo utiliza apertura,
verificación, corrección de orientación, redimensionado y exportación WEBP,
no operaciones ImageMath. La auditoría previa no encontró uso de esa superficie
en el código de ejecución del backend.

## Controles implementados

- Lista explícita de formatos JPEG, PNG, WEBP y GIF en las dos aperturas de
  datos de entrada. Se limita la identificación a los decodificadores del
  catálogo desde el inicio, antes de la verificación de formato.
- Verificación de la salida mediante el decodificador WEBP exclusivamente.
- Se conservan los límites de bytes y píxeles, validación de contenido,
  transparencia y normalización existentes, sin reprocesar datos comerciales.
- Regresiones estáticas que alertan sobre imports/referencias a ImageMath,
  y regresiones reales de Pillow para los cuatro formatos soportados,
  formatos ajenos benignos, transparencia, límites y contenido inválido.

## Estado del riesgo

**Mitigación de aplicación; no corrección de la biblioteca.** El paquete
sigue figurando como vulnerable en pip-audit. No se ignora el CVE, no se
agregan exclusiones al pipeline, ni se afirma que el sistema haya quedado
libre de vulnerabilidades. La comprobación estática no demuestra ausencia
de código dinámico o de usos en dependencias externas.

Antes de certificar producción: verificar si se publicó una versión
corregida, actualizar y ejecutar de nuevo pruebas y auditoría. Si aún no
existe versión corregida, el responsable del sistema debe decidir sobre
el riesgo residual documentado antes de autorizar el despliegue, sin
deshabilitar globalmente el control de vulnerabilidades.

Referencias:
- https://github.com/advisories/GHSA-rr9w-vmjp-9cg9
- https://pypi.org/project/pillow/
- https://pillow.readthedocs.io/en/stable/reference/Image.html

Pruebas aisladas desde backend:
`python -B -m unittest discover -s tests -p "test_pillow_decoder_security.py" -v`
Los casos reales requieren Pillow con WEBP; si no está instalado se marcan
como omitidos y quedan pendientes, no como aprobados.
