# REM-10.C — Imagenes de produccion Alpine

Evidencia REM-10.B (base de seguridad 2026-12-30T01:16:59Z):
Nginx 135 a 0, Node 12 a 0, Redis 43 a 0 asociaciones CVE-paquete
del sistema operativo, todas las severidades y sin exclusiones.
Nginx 1.30.9 se obtiene del registro oficial ghcr.io/nginx/nginx-unprivileged
por digest; Node 24.24.0 y Redis 7.4.12 preservan el motor previamente auditado.

- Tienda y panel: ambas etapas fijadas por digest; upgrade APK de la rama
  estable durante el build; se preservan binarios y modulos upstream de Nginx
  y se vuelve a UID 101 antes de la etapa de aplicacion.
- Proxy y Redis: Dockerfiles propios en docker/production, sin cambio en los
  volumes, comandos, healthchecks, puertos, redes ni entorno del servicio.
- Los contextos frontend tienen listas de inclusion de produccion; se excluyen
  .env, configuraciones npm privadas, llaves, pruebas y archivos de datos.
- Las ramas anteriores de Alpine usan main; Node 3.25 usa main y community.
  Revisar soporte Redis/Alpine 3.22 antes de abril de 2027, Nginx/3.24 antes
  de mayo de 2028 y community/3.25 antes de mayo de 2027. Estas son fechas
  internas conservadoras, no fechas oficiales EOL.
- Los resultados locales son evidencia por digest de imagen, plataforma
  linux/amd64 y fecha de DB del escaner, no una garantia futura. Un nuevo
  build debe volver a escanearse antes de desplegar; no usar una etiqueta
  upstream anterior ni omitir la construccion de Redis y proxy.
- No se cambia MariaDB en esta fase. No se acepta automaticamente una CVE,
  se conserva el gate Python/Pillow, y no se certifica aun la aplicacion.

Referencias:
https://github.com/nginx/docker-nginx-unprivileged
https://www.alpinelinux.org/releases/
https://docs.docker.com/reference/compose-file/build/
