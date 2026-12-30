# Concurrencia de posventa con MariaDB

## Contrato de la corrección

En MariaDB con aislamiento de instantánea activo, una lectura bloqueante
puede detectar que una fila cambió después de establecer la instantánea
de la transacción (ER_CHECKREAD, 1020). No se cambia el aislamiento global.

Las escrituras de posventa (solicitud, revisión, recepción, reserva monetaria
y registro externo) usan una transacción completa y hasta tres intentos
ante los códigos recuperables 1020, 1205 y 1213 **antes** de intentar commit.
Cada intento revierte el anterior, vuelve a tomar los bloqueos y recalcula
los importes. La cuota HTTP se aplica una sola vez. Se comprueba otra vez
la cuenta y el rol administrativo tras un rollback.

No se reintentan errores de conexión desconocidos ni fallos de commit,
refresh o serialización. Ante agotamiento o un conflicto durante commit,
la API devuelve 503 con Retry-After y pide consultar el estado antes de
volver a solicitar el registro. Una referencia duplicada sigue siendo 409.
No se ejecutan transferencias ni se invocan pasarelas de reembolso.

## Evidencia REM-10.D.7.R2 (29/12/2026)

Candidata SHA-256 (LF):
`8151b13e297f1f03d4879ceeaad8f138bc06310b3d0901b198d048a8b807911e`.

En dos laboratorios descartables (test y configuración production):
- MariaDB 11.8.10 / InnoDB / REPEATABLE READ / snapshot isolation ON.
- 4 de 4 escenarios de reembolso aprobados por modo.
- 5 conflictos 1020 y 1 conflicto 1213 observados por modo.
- 6 de 6 escenarios de cuota de Redis 7.4.12 aprobados por modo.
- 6 de 6 comprobaciones HTTP básicas aprobadas por modo.

Los datos fueron sintéticos; la prueba de carreras de reembolso neutralizó
el envío de notificaciones y no hizo movimientos externos. El modo production
fue una configuración de laboratorio, no un despliegue. La integración de
notificaciones, la regresión completa, las imágenes finales, CI y la
certificación global siguen pendientes.
