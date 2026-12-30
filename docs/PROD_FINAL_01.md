# PROD-FINAL-01 — Integración local candidata

Compose integra la receta MariaDB 11.8.10 y usa un volumen nuevo prod_db_v118_data.
El volumen anterior prod_db_data no se tocó ni se migró. No ejecutar el Compose contra datos reales hasta aprobar FINAL-02/03/04.
El usuario del backend es UID/GID 10001; verificar permisos de uploads en el entorno definitivo.
Utilizar contraseñas DB aleatorias URL-safe (por ejemplo 64 caracteres hexadecimales) y distintas.
Las imágenes de laboratorio de frontends tienen URLs reservadas .invalid y NO se pueden desplegar sin reconstruir con orígenes reales.
No se ejecutó docker compose up. La auditoría Python (incluido Pillow), JS, secretos/SAST y regresión integral quedan para FINAL-02.
Se reconstruyeron seis imágenes; backend y reservation-worker comparten receta.

| Rol | ID de imagen | Hallazgos OS |
|---|---|---|
| db | sha256:0ddb2467eea89e37d30bb259ab7db3871d15f69442de53a866d6a438436d6d4c | 0 |
| redis | sha256:b4408f1744711c3dda690716bebb61db77ddeaac4b11a4957852bb72c1366958 | 0 |
| backend | sha256:cf73a334c52f1610b009d6454dfe29560b83d22166d8c35b7058b3858cd864fb | 0 |
| proxy | sha256:34ee448f800c6d83bfa2ca175872c09d319e28602ca57f2499186eb5641dff20 | 0 |
| frontend | sha256:f79297cfe60ac7b72f27d4016be8f0f5f3e445f21f0f28ba5afc3147c9ef60eb | 0 |
| frontend-admin | sha256:fdb5ddafde4362a661bbe3c11681e4993e56f82a2792d1263799b8e18ec13e5a | 0 |
