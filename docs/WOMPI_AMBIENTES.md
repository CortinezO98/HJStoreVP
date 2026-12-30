# Aislamiento de ambientes Wompi

La aplicación y la pasarela deben pertenecer al ambiente apropiado. Una configuración
inconsistente mantiene Wompi deshabilitado: no crea checkout, no consulta una
transacción y no acepta notificaciones de pago. No impide operar otros métodos autorizados.

| ENVIRONMENT | WOMPI_ENV | WOMPI_ALLOW_LIVE_PAYMENTS | Llaves requeridas |
| --- | --- | --- | --- |
| development / test / staging | sandbox | false | test |
| production | production | true | prod |

Cualquier otra combinación mantiene la pasarela deshabilitada. Activar el opt-in
no sustituye la validación de las cuatro credenciales. El panel de integraciones
usa el mismo control del backend, y su estado no certifica conectividad.

Separar las instancias, bases de datos, llaves, URL de retorno y URL de eventos
de prueba y producción. No promover datos, pedidos, referencias ni observaciones
de sandbox a producción. Configurar las URL de eventos por separado en Wompi.
El webhook exige el ambiente declarado y firma válida, además de la consulta
autenticada a la API correspondiente antes de afectar pedidos.

Addi y Sistecréditos continúan deshabilitados en producción; sus contratos reales
de integración requieren validación independiente con los proveedores.

Referencias oficiales:
- https://docs.wompi.co/docs/colombia/ambientes-y-llaves/
- https://docs.wompi.co/docs/colombia/eventos/

Pruebas aisladas, sin red ni infraestructura:
`python -B -m unittest discover -s tests -p "test_wompi_environment_isolation.py" -v`
desde el directorio backend.
