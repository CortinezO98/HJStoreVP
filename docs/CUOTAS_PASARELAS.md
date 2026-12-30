# REM-04.B — Cuotas distribuidas de pasarelas

Todas las rutas identificadas que originan llamadas a Wompi, Sistecréditos y
Addi reservan las cuotas antes de llamar al proveedor, usando Redis compartido.
La generación local de checkout Wompi también tiene un límite independiente.
No se habilitan proveedores, no se crean cobros ni se alteran las reglas de
conciliación de las fases anteriores.

## Presupuestos iniciales de la aplicación

Ventana fija de 60 segundos; cada fila tiene contadores separados.

| Pasarela y operación | Operaciones por identidad | Presupuesto compartido | Coste por operación |
| --- | ---: | ---: | ---: |
| Wompi checkout local | 10 por usuario | 120 enlaces | 1 |
| Wompi conciliación cliente | 10 por usuario | 30 consultas | 1 |
| Wompi consulta/conciliación administrativa | 30 por administrador | 30 consultas | 1 |
| Wompi webhook validado | 8 por transacción | 60 consultas | 1 |
| Sistecréditos iniciación | 5 por usuario | 20 llamadas | 1 |
| Sistecréditos webhook validado | 8 por transacción | 40 llamadas | 1 |
| Addi iniciación | 5 por usuario | 20 llamadas | 2 |
| Addi webhook validado | 8 por transacción | 40 llamadas | 2 |

Son políticas conservadoras propias del comercio, NO cuotas oficiales de los
proveedores, ni garantía de capacidad. Ajustar con pruebas de carga y cuotas
contractuales confirmadas antes de producción. Addi reserva dos llamadas por
operación (OAuth + aplicación/consulta) antes de registrar el marcador de
iniciación. No se devuelven unidades si falla una llamada posterior.

La operación Lua comprueba y consume las dos cuotas atómicamente en el Redis
standalone configurado, con claves HMAC por ambiente, proveedor, operación e
identidad; no almacena identificadores originales ni credenciales. El rechazo
no incrementa contadores. Redis inaccesible implica bloqueo también en sandbox,
aunque se desactive AUTH_RATE_LIMIT_ENABLED. Los presupuestos separados reservan
capacidad para webhooks y administración frente a tráfico de compradores. Una
ventana fija admite ráfagas cerca de sus límites; no es un límite de concurrencia.

## Comportamiento

- Exceso: HTTP 429 con Retry-After: 60.
- Fallo de Redis: HTTP 503 con Retry-After: 60.
- Firma/estructura inválida: no consume presupuesto de proveedor.
- Una negativa de cuota no altera pedidos, pagos, stock ni referencias y no
  responde HTTP 200 a un webhook que no se haya procesado.
- La consulta administrativa de solo lectura comparte presupuesto con la
  conciliación administrativa.
- No se aprueba una transacción a partir del webhook sin consultar al proveedor.

Wompi reintenta eventos cuya respuesta no es HTTP 200, pero los reintentos son
limitados. Supervisar 429/503, latencia y salud de Redis, y atender pagos
pendientes mediante la cola y conciliación de las fases anteriores. No asumir
entrega indefinida ni reintentos de otros proveedores: sus contratos están
pendientes de validación. Referencia: https://docs.wompi.co/docs/colombia/eventos/

Las cuotas se aplican en las rutas actuales antes de la operación completa.
Toda ruta nueva, worker o llamada directa a los adaptadores deberá reservar
la cuota correspondiente antes de invocarlos. No compartir Redis entre
datos comerciales y ambientes de prueba. Se requiere Redis persistente con
política noeviction y supervisión; no borrar las cuotas durante operación.

## Validación

Desde backend, pruebas de contrato aisladas:
`python -B -m unittest discover -s tests -p "test_payment_rate_limits.py" -v`

Los tests HTTP de payment_limits_http y test_a01_credit_webhooks emplean el
conftest de SQLite efímera y un simulador Redis de pruebas. Antes de la
certificación final ejecutar esas regresiones y comprobar Lua/TTL con Redis
real desechable, nunca con el Redis de aplicaciones comerciales.
