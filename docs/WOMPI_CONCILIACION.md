# Conciliación operativa de Wompi

Procedimiento para un futuro entorno habilitado, después de certificar migraciones,
pruebas y configuración de la pasarela. No ejecutar con pagos reales durante la
remediación local.

## Regla de seguridad

Un intento DECLINED, ERROR o VOIDED no demuestra el fracaso definitivo de un pedido.
Wompi permite reintentos con distinto ID para la misma referencia.
La consulta autenticada de un ID informa sobre esa transacción, no prueba que sean
todos los intentos de la referencia. El tiempo transcurrido tampoco prueba que no
pueda aparecer una aprobación posterior.

## Operación

1. Localizar pendientes con GET /api/v1/commerce-operations/payment-recovery-queue?provider=wompi.
2. Consultar GET /api/v1/commerce-operations/wompi-attempts?order_id=ID y filtrar
   por el ambiente correspondiente. Revisar observaciones en
   GET /api/v1/commerce-operations/wompi-attempts/ID/observations.
3. En el portal de comercio de Wompi del mismo ambiente, buscar por número de
   pedido y comprobar todos los intentos y sus IDs. No compartir llaves privadas,
   datos de tarjetas ni payloads en tickets de soporte.
4. Si hay un ID que debe volver a verificarse, un superadministrador autenticado
   por los controles habituales del sistema puede llamar a:
   POST /api/v1/payments/wompi/admin-reconcile, con JSON de ejemplo:

   ```json
   {"order_number": "REFERENCIA-DE-PRUEBA", "transaction_id": "ID-DE-PRUEBA"}
   ```

   No enviar estado, monto ni moneda desde el navegador: se consultan al proveedor.
   Se verifica la identidad, el ambiente configurado, la referencia y la
   consistencia comercial, y se registra el resultado y el ID del operador.
   La repetición de la misma observación del mismo operador es idempotente.
5. Interpretar la respuesta:

   - paid: se reconoció una aprobación válida existente; no se inició un cobro.
   - pending: no se encontró una aprobación aplicable para ese intento. Se conserva
     la reserva; otros intentos pueden existir.
   - cancelled: el pedido ya estaba cancelado; no se liberó nuevamente el stock.
   - 409: discrepancia o transición no permitida. Revisar historia de intentos y
     escalar a soporte. No forzar estado ni inventario.
   - 503: consulta o persistencia temporalmente no disponible; reintentar después
     mediante la misma referencia y el mismo ID, no crear un pago nuevo.

## Cierre de casos sin aprobación

Si todos los intentos visibles fallaron, no liberar stock automáticamente. Abrir
caso con Wompi y documentar la confirmación de que no existe ningún cobro aceptado,
en curso ni posibilidad de aprobar una sesión de checkout activa para esa referencia.
Escalar al responsable comercial. Mientras no haya un procedimiento de cierre
definitivo confirmado por la pasarela e implementado y probado en la aplicación,
la reserva permanece protegida. No ejecutar SQL manual, no editar directamente
el estado, no reutilizar una referencia cancelada y no reiniciar cobros para conciliar.

La liberación segura definitiva de reservas asociadas a sesiones Wompi iniciadas
queda pendiente de validar con la pasarela. Las reservas sin pago iniciado
mantienen el mecanismo normal de expiración.

Referencias oficiales:
- https://docs.wompi.co/docs/colombia/reintento-de-pago/
- https://docs.wompi.co/docs/colombia/seguimiento-de-transacciones/
