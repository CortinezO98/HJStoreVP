# REM-08.B — revisión de alertas restantes de Bandit

- **B311 (physical_sales.py):** se reemplaza random.choices por secrets.choice
  y se amplía el sufijo alfanumérico de 6 a 16 caracteres. Se conserva el
  prefijo FIS y la fecha; los números existentes no cambian. La nueva longitud
  es 29 caracteres, dentro de String(50). El espacio de sufijos es 36^16,
  pero la garantía de unicidad sigue siendo el índice UNIQUE en la base.
  No hay migración ni cambios en la transacción de venta; una eventual
  colisión queda rechazada por la restricción, no se reintenta automáticamente.
  El número no es un secreto ni reemplaza la autorización de acceso.
- **B106 (auth.py):** el refresh_token literal vacío solo pertenece al
  resultado de enrolamiento MFA obligatorio. No entrega una credencial de
  renovación; conservar el contrato y comprobar el tipo mfa_enrollment.
- **B105 (register.py):** token_type= bearer representa el esquema de
  autenticación, no una credencial. Los tokens se generan mediante los
  servicios de seguridad en tiempo de ejecución.
- **B405 (seo.py):** Element, SubElement y tostring serializan el sitemap.
  No se parsea XML recibido de un cliente. Verificar que no se añadan
  parsers ni usos de esos símbolos fuera del generador.

Los tres últimos avisos son candidatos a falsos positivos sujetos a
las comprobaciones del código real y del escaneo integral. Se conservan
visibles en Bandit: no hay nosec, exclusiones de reglas ni cambios
cosméticos en los contratos de autenticación o SEO.

Antes de integrar, verificar consumidores del formato FIS y regresiones de
venta física, inventario y caja. Los tests aislados no usan la base de datos
existente ni servicios externos. La revisión de seguridad no constituye
por sí sola una certificación de producción.
