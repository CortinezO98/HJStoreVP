# Clasificación de hallazgos históricos de Gitleaks

REM-05.A: auditoría de contexto AST sobre la revisión original `26f54c1ef725c36afbe19d0a1b71c9f6c4711d22`. Siete hallazgos generic-api-key en tres grupos de valores; todos corresponden a datos utilizados en tests. La copia de trabajo tenía dos hallazgos en los mismos contextos. No se identificó evidencia de que estos valores fueran credenciales productivas; el análisis no prueba que nunca se hayan reutilizado fuera del repositorio. Si alguno fue reutilizado, debe revocarse/rotarse en el sistema correspondiente.

| Commit | Archivo | Línea original | Contexto |
| --- | --- | ---: | --- |
| `26f54c1ef725c36afbe19d0a1b71c9f6c4711d22` | `backend/tests/test_web_checkout_retry.py` | 35 | identificador de idempotencia en helper de prueba |
| `07b3f178da39bddb6be89bc2e253e8799d2908f4` | `backend/tests/test_phase_e2_purchase_auth.py` | 52 | contraseña ficticia de registro |
| `28cf07873166208af5f50ec2d914a109b9faae5c` | `backend/tests/test_phase_e2_purchase_auth.py` | 52 | contraseña ficticia de registro |
| `e5ea8a0e2166db1e9e1ce4e0d998b1ab1a044206` | `backend/tests/test_phase_e2_purchase_auth.py` | 52 | contraseña ficticia de registro |
| `66edbd540092b997ec38b260b0452caa953f2e6a` | `backend/tests/test_phase_e2_purchase_auth.py` | 52 | contraseña ficticia de registro |
| `f85a33721be4c4adc47cd41587bf429796933f64` | `backend/tests/test_phase_e2_purchase_auth.py` | 51 | contraseña ficticia de registro |
| `a9c85356e5ce1b658c09d8821db36613a9ed4e1e` | `backend/tests/test_user_lifecycle.py` | 93 | contraseña ficticia de restablecimiento en prueba de autorización |

## Tratamiento

- Las contraseñas válidas del test de registro se generan al ejecutar cada caso. Se conserva el caso de contraseña débil y las comprobaciones de registro/login.
- El helper de checkout usa una clave generada una vez por ejecución del módulo; los reintentos mantienen el mismo identificador.
- El hallazgo histórico del test de restablecimiento no está en el reporte de hallazgos de la copia actual; no se cambia ese test por este motivo.
- No se modifica el historial ni se agregan excepciones globales, exclusiones de tests, comentarios de supresión ni baselines automáticos. Los siete hallazgos históricos documentados pueden persistir al volver a escanear todo el historial.
- El escaneo de la copia actual y el de historial completo son controles diferentes. La clasificación histórica no excluye nuevos hallazgos aunque aparezcan en los mismos archivos.
- La certificación exige escaneo actual limpio y regresiones de los tests afectados.
