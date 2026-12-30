# Backport temporal de Pillow (CVE-2026-137940)

- Fecha: 2026-12-30.
- Version base conservada: Pillow 13.0.0. No se falsifica la version del paquete.
- Correccion upstream: https://github.com/python-pillow/Pillow/commit/f1d7ae17507a9131ee5f7599dd045a6ef4d40e08
- Aviso: https://github.com/advisories/GHSA-rr9w-vmjp-9cg9
- Sdist oficial SHA-256: `cdcd1ba258178f7356d74170c9a81ba4eab6a5d55748bc402a5a2a6fe6be3510`
- Parche oficial C SHA-256: `4de9b1222700320668d0c017893c5fe98530525741368c815087f725b5c6f514`
- Fuente C corregida SHA-256: `f76036062f9ee3f82398cf50856a5653e9ed38671b2fd5b1e9df888c179ea8ec`
- Extension original SHA-256: `49b33d7fdd033556123960257aebde94d2ac31b8e7fbf7910627a9346dcba9d2`
- Extension corregida SHA-256: `5a678a8cc48f62188ae7fb333c72104d916c06a5d1586382fda0039d8a15f6d5`
- Imagen Docker local validada: `hjstorevp-final03d-backend:lab-32aef4793b10`, `sha256:adf3f0644973bbadd0b3c13b05b7bfecac0368049030a2af84418ce35a5f1c1f`.

La receta usa una etapa separada para el compilador, con las versiones observadas en PROD-FINAL-03.A.
El helper contiene el diff oficial y los bytes exactos de `_imagingmath.c` reproducidos
con git apply en PROD-FINAL-03.A y comprobados nuevamente, ambos fijados por SHA-256.
La etapa Docker verifica el sdist original y su archivo C original antes de escribir
los bytes corregidos, evitando diferencias de aplicacion de parche entre plataformas.
El binario final se valida por hash antes de instalarlo. El runtime hereda la receta previa, conserva
el usuario no root y no contiene el compilador. Se preserva Pillow 13.0.0 en METADATA y se actualizan
RECORD y la evidencia `HJSTOREVP_BACKPORT.json` del artefacto realmente modificado.

El comando `python -B /usr/local/libexec/hjstorevp/pillow_backport.py verify` comprueba el binario cargado,
la procedencia, RECORD y la regresion de ImageMath. La prueba no necesita red.
El helper pertenece a root (0444); los directorios libexec/hjstorevp permiten
recorrido al usuario appuser (0755) sin permitirle modificar el helper ni su
directorio. La construccion y el ensayo en runtime verifican estos permisos.
Dockerignore conserva las excepciones preexistentes (incluido bootstrap_admin.py)
y solo agrega la excepcion exacta del helper. La copia auxiliar bajo /app se
retira; se comprueba la igualdad del contenido operativo de /app con la imagen
FINAL01, salvo las dos recetas de construccion si estan presentes.

## Control de seguridad pendiente

No se cambia la politica CI ni el resultado bruto de pip-audit en esta fase. Una auditoria basada
solamente en version puede seguir reportando el CVE aun con el backport aplicado. Una futura
clasificacion como corregido debe estar limitada al artefacto exacto verificado, nunca a todas las
instalaciones de Pillow 13.0.0. No habilitar produccion hasta cerrar la certificacion.

Retirar el backport, hashes y regla de clasificacion al migrar a una version oficial corregida,
repetir las auditorias/preparacion de imagen y reconstruir desde fuentes.

## PROD-FINAL-03.D: remediacion del helper

- Descarga TLS verificada en origenes fijos del indice y sdist; no sigue redirecciones.
- Extension root 0644, no escribible por appuser y sin permiso de ejecucion innecesario.
- Helper SHA-256: `def5315104043b13863ff5955e833bff27349a4e0792cee1294c00d78cd2bf47`.
- Mismo sdist, parche, fuente y binario verificado; sin exclusiones ni cambios de politica CI.
