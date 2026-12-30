# MariaDB 11.8 candidata para producción (REM-10.D.8.R2 / REM-10.D.9)

## Alcance y evidencia

Receta propia basada en Alpine 3.25.1 fijada por digest y paquetes firmados del
repositorio estable main. MariaDB 11.8.10-r0, cliente y backup fijados. No es una
imagen oficial de MariaDB. La imagen candidata de laboratorio fue identificada
por sha256:943b922e67f985fe0d47a9514615412f62a17d96088935aded910cb24a801505.
El informe REM-10.D.8.R2 del 30 de diciembre de 2026 registró 41 paquetes y cero
hallazgos OS en Trivy, sin exclusiones. Esto no garantiza ausencia de riesgos.

Se verificaron inicialización, autenticación, permisos, usuario no root,
persistencia tras recreación, respaldo y restauración lógica de datos sintéticos,
integridad referencial y rechazo de volúmenes ajenos y contraseñas inválidas.
REM-10.D.9 incorpora los archivos exactos y comprueba conectividad privada con
SQLAlchemy y PyMySQL del backend anterior. Falta reconstruir el backend final y
probar el stack completo. No se modifica docker-compose.production.yml.

## Soporte y renovación

Consultados el 30-12-2026:
- Alpine: https://www.alpinelinux.org/releases/ — rama 3.25 (main), soporte hasta
  2028-11-01. El paquete MariaDB utilizado procede de main.
- MariaDB: https://mariadb.com/docs/release-notes/community-server/11.8/what-is-mariadb-118
  — rama 11.8 LTS mantenida por upstream hasta junio de 2028.

Usar el horizonte más conservador, revisar versiones y escanear cada imagen
reconstruida. Trivy aún no reconocía la fecha de fin de soporte de Alpine 3.25
en su lista; el calendario oficial resuelve esa incertidumbre puntual, no prueba
la cobertura total del escáner.

## Contrato de ejecución y datos

- Ejecutar como UID 101 / GID 102, sin capacidades adicionales, sin privilegios,
  con raíz de filesystem de solo lectura y tmpfs para /run/mysqld y /tmp.
- No publicar 3306; conexión entre contenedores por red privada.
- Variables MYSQL_DATABASE, MYSQL_USER, MYSQL_ROOT_PASSWORD y MYSQL_PASSWORD
  (también se admiten archivos de secretos para las dos contraseñas). Contraseñas
  distintas, 32-512 bytes ASCII imprimibles. Generar y custodiar los secretos;
  no registrarlos ni incluirlos en Git. Usar codificación URL de los componentes
  de la DSN cuando corresponda.
- La cuenta de aplicación tiene permisos en su esquema, necesarios para las
  migraciones; no en otros esquemas. root solo local. Healthcheck usa cuenta
  local sin privilegios administrativos.
- El datadir nuevo se inicializa una sola vez; reiniciar no rota contraseñas.
  La receta rechaza datadir antiguo, ajeno o parcialmente inicializado.
- Nunca montar prod_db_data existente (MariaDB 10.11) en el motor 11.8. Planificar
  migración lógica hacia volumen nuevo, copia y restauración verificadas, pruebas
  de migraciones y reversión. Mantener el volumen anterior intacto.
- Solo se incorporan archivos locales. No se autoriza despliegue, uso de datos
  reales ni migración de volumen existente. La certificación integral sigue
  pendiente.
