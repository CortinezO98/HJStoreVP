# Seguridad de la imagen de producción del backend

## REM-09.A: evidencia inicial

Trivy 0.77.0, con base reciente y escaneo OS sin exclusiones: Debian 13.8,
135 paquetes; 1.962 asociaciones CVE-paquete (1.241 identificadores únicos),
3 críticas, 173 altas, 626 medias, 934 bajas y 226 sin severidad conocida.
No se reportó versión corregida para estas asociaciones.

Linux-libc-dev concentra 1.035 asociaciones (incluidas las 3 críticas);
binutils y sus subpaquetes concentran otras 560. Las cabeceras no son el
kernel del host. No se afirma explotabilidad de cada asociación.

## REM-09.B: reducción del runtime

Se elimina la instalación de gcc, default-libmysqlclient-dev y pkg-config
del Dockerfile.production. El build anterior instaló las dependencias de
Python desde wheels. PIP_ONLY_BINARY=:all: obliga a usar wheels y falla si
alguna dependencia requiere compilarse desde sus fuentes. No se cambian
el Dockerfile de desarrollo, las versiones Python declaradas ni el driver
PyMySQL, y se conserva el usuario no privilegiado y el comando de arranque.

La candidata nueva debe demostrar que no contiene las herramientas ni
cabeceras identificadas, que los imports y pip check pasan, y que Trivy
escanea la imagen exportada correcta. Se conserva la imagen previa para
comparar. El escaneo no arranca la API ni modifica la base de datos.

No se usa .trivyignore, ignore-unfixed ni filtros de estado para aprobar.
Se incluyen todas las severidades; los hallazgos restantes se analizan
según disponibilidad de corrección y contexto de ejecución. La ausencia
de un paquete en la imagen minimizada no certifica el kernel del host.
Pillow y las dependencias Python requieren sus propias auditorías. La
separación de pytest/ruff del runtime y el lock de transitivas son mejoras
distintas; no se modifican en esta fase.

Referencias:
- https://docs.docker.com/build/building/best-practices/
- https://pip.pypa.io/en/stable/topics/secure-installs/
- https://packages.debian.org/stable/linux-libc-dev


## REM-09.E: candidata Alpine

REM-09.C confirmó que 237 asociaciones OS de Debian 13.8 eran heredadas,
sin actualizaciones disponibles mediante APT. REM-09.D comparó las bases
con una misma DB Trivy, sin exclusiones: Alpine 3.25.1 redujo el total de
237 a 14 (altas de 53 a 4, críticas 0 en ambas). Las 14 tienen versión
corregida reportada. La comparación entre distribuciones no equivale a
una eliminación automática de CVE.

Se fija la base oficial Python 3.12 Alpine por el digest exacto probado
y se configuran explícitamente main y community mediante HTTPS para v3.25.
Se ejecuta apk con --repositories-file y --no-cache para upgrade,
limitado a esos repositorios estables,
sin edge, paquetes fuente ni compiladores. Se conserva appuser (UID/GID
10001), /app/uploads, el comando de arranque y PIP_ONLY_BINARY=:all:.
Alpine ya ocupa GID 999; antes del despliegue verificar permisos de volúmenes
con el nuevo UID/GID. No se cambian volúmenes existentes en esta fase.
El archivo requirements-production-constraints.txt fija las 64 versiones
observadas en la candidata anterior; mantiene requirements.txt intacto.
Debe actualizarse junto a las dependencias y auditarse la imagen efectiva.

Esta fase exige comprobar la imagen construida, versiones Python,
pip check, imports, pruebas de decodificadores y Trivy OS sin supresiones.
Una actualización reportada por Trivy no prueba disponibilidad para la
arquitectura: se confirma en el resultado del build y escaneo.
No certifica Pillow ni el resto del sistema; falta la prueba integrada
del backend, MariaDB, Redis y frontends y las demás auditorías.

Referencias:
- https://www.alpinelinux.org/releases/
- https://pkgs.alpinelinux.org/package/v3.25/main/x86_64/busybox
- https://pkgs.alpinelinux.org/package/v3.25/main/x86_64/sqlite-libs
- https://pkgs.alpinelinux.org/package/v3.25/main/x86_64/krb5-libs

## REM-09.F — Gate OS de la imagen y paridad Python

Evidencia local REM-09.E R3, 29/12/2026: candidata Alpine 3.25.1,
38 paquetes APK, cero hallazgos OS de todas las severidades (sin excepciones),
64 versiones Python idénticas y usuario appuser UID/GID 10001. Trivy 0.77.0,
DB actualizada 2026-12-29T19:07:49Z. Esta evidencia no certifica el riesgo
Python pendiente ni la aplicación completa.

El workflow `security-container-os.yml` construye desde el Dockerfile
productivo linux/amd64, con pull y sin caché, y ejecuta el gate
`scripts/ci/verify_container_os.py` contra la imagen que acaba de construir.
Trivy se fija por digest; descarga su DB oficial a una caché efímera
(actualizada hace menos de 48 horas) y escanea el tar sin red, sin Docker
socket, sin montar el repositorio y sin ignorar avisos. Verifica hashes
de configuración/capas, plataforma, inventario APK, todas las severidades
incluida UNKNOWN, código del escáner y fin de soporte. Se publica un
resumen, no la configuración JSON completa de la imagen.

El gate también verifica UID/GID y la coincidencia exacta de todas las
versiones Python instaladas con `requirements-production-constraints.txt`.
El job de auditoría Python de Phase D instala con esas mismas constraints
y exige la misma paridad antes de auditar el inventario de pip-audit.
Se conserva la política sin exclusiones para Pillow y demás avisos Python.

Alpine v3.25 tiene soporte main hasta 2028-11-01; community normalmente se
soporta hasta la siguiente versión estable. Como Trivy aún no reconoce la
rama en su lista EOL, se exige revisión explícita del soporte antes del
2027-05-01 (fecha conservadora de revisión interna, no fecha oficial EOL).
Cambiar de rama o alcanzar esa fecha bloquea hasta actualizar y revisar
la política. Fuente oficial: https://www.alpinelinux.org/releases/
Referencia del escáner: https://trivy.dev/docs/latest/guide/references/configuration/cli/trivy_image/

Códigos: 0 = gate aprobado; 1 = hallazgos OS o fin de soporte detectado;
2 = error técnico o evidencia insuficiente/incoherente. Se ejecuta en PR
a main, push a main/rama de remediación, semanalmente en rama por defecto y
manualmente. Añadir el check a la protección de main luego de verificar su
ejecución en GitHub. No despliega ni inicia API, MariaDB o Redis.
El gate no sustituye las auditorías de los demás contenedores ni las
pruebas integradas. El escaneo debe repetirse sobre la imagen final que
se vaya a desplegar; apk upgrade puede cambiar el resultado de otro build.
