# Reembolsos de posventa: importe y conciliación

Los endpoints registran una solicitud y la declaración documental de una
operación externa, no realizan transferencias ni verifican automáticamente
una devolución del dinero en la pasarela.

## Importe de mercancía

- Se utilizan exclusivamente cantidad, precio unitario, subtotal, cupón y
  total del pedido original almacenados en base de datos.
- Se verifica que el subtotal coincide con las líneas y que el total es el
  subtotal menos el descuento más el envío.
- El neto de mercancía se distribuye proporcionalmente por línea en centavos.
  Se asignan residuos de redondeo por mayor residuo y, en caso de empate,
  por ID de línea. Las primeras unidades de cada línea reciben sus centavos
  restantes. Así, la suma de todas las devoluciones parciales equivale al
  neto original de mercancía (sin el transporte).
- El importe al crear el caso es una estimación. El importe que se devuelve
  en la respuesta de request-refund es el definitivo reservado por el sistema.
  Puede variar por el orden de asignación, especialmente en los centavos.
- Un caso de mercancía cuyo importe neto es cero no genera solicitud de
  transferencia; se procesa la recepción física y se revisa su cierre.
- El envío no se incluye automáticamente en esta asignación de mercancía,
  igual que en el flujo anterior. Cualquier devolución de transporte u
  obligación adicional se debe definir y tramitar mediante la política
  de devoluciones aprobada; no se considera resuelta por esta remediación.

## Operación

1. Aprobar el caso y registrar la recepción física de las unidades.
2. Solicitar el reembolso. Verificar el importe definitivo de la respuesta.
3. Solo después de esa confirmación, tramitar exactamente ese importe
   por el procedimiento externo autorizado. No usar importes de pantalla
   antiguos ni sumar el envío automáticamente.
4. Confirmar el resultado real, la moneda, el importe y la referencia única
   del movimiento externo antes de registrar el reembolso documentado.
   Introducir manualmente el importe del comprobante (hasta dos decimales, sin
   separadores de miles). La nota debe explicar la verificación efectuada.
   El contrato de record-refund exige confirmed_amount como texto decimal y
   confirmed_currency igual a COP, además de la confirmación booleana explícita.
   El sistema rechaza una diferencia de un centavo. No verifica el banco en
   tiempo real: sigue siendo un registro documental, no una transferencia.
5. Si hay una respuesta 409 de conciliación, no repetir el pago ni cambiar
   manualmente importes, estados o inventario. Revisar las evidencias del
   proveedor y elevar el caso al responsable autorizado.

## Casos previos al cambio

Una solicitud antigua que todavía no se ha reservado monetariamente se
recalcula al solicitar el reembolso. Un importe ya reservado (pending_external)
o documentado (externally_recorded) no se modifica automáticamente. Si no
encaja en el cupo neto de la línea, se impide continuar por el flujo ordinario.
Esto puede bloquear incluso el registro de un movimiento externo histórico:
no significa que el movimiento no exista. Conservar el soporte externo y
escalar la discrepancia para conciliación, sin generar otro pago.

No se ejecuta una migración de importes históricos, ni se reescribe un
comprobante o una nota crédito previamente registrados.

## Validación

- Pruebas de asignación de centavos sin red, BD ni credenciales.
- Regresión integral de posventa, fidelización, comprobantes, notas crédito
  y pruebas con dos conexiones MariaDB independientes pendientes antes
  de producción. SQLite por sí solo no prueba bloqueos InnoDB.


## Fidelización y prueba de concurrencia

Los ajustes de puntos se calculan sobre la suma de mercancía externamente
reembolsada por pedido: un punto por cada 1.000 COP acumulados, limitado a los
puntos efectivamente ganados y descontando ajustes anteriores. No se reescriben
movimientos históricos ni se asignan compensaciones automáticamente.

Se incluye backend/e2e_refund_concurrency.py para una validación posterior en
un proyecto Docker E2E nuevo, desechable, con el esquema ya inicializado.
Exige permiso explícito HJSTORE_E2E_REFUNDS=1, host db-e2e, esquema hjstore_e2e,
ambiente development, servicios de envío y pagos reales deshabilitados y
tablas InnoDB. Usa dos conexiones REPEATABLE READ independientes, crea
exclusivamente datos sintéticos y llama a las funciones transaccionales sin
HTTP, pasarelas ni notificaciones externas. No sustituye las pruebas HTTP.

No ejecutar en el stack de desarrollo habitual ni en producción. En caso de
503 por contención, verificar estado y referencia antes de intentar otro
registro. Nunca repetir un movimiento bancario por un error de esta API.
