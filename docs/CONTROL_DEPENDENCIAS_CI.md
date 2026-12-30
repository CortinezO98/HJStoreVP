# Política de dependencias en CI (REM-07.B)

- Tienda y panel: npm audit examina el lockfile e incluye dependencias
  de desarrollo, opcionales y peer. Los niveles moderado, alto y crítico
  bloquean; los niveles bajo e informativo se mantienen en el informe.
- Backend: instalar requirements.txt en un entorno virtual efímero de Linux,
  con pip 26.2; comprobar pip check y exportar todas las versiones instaladas.
  El auditor pip-audit 2.10.1 se instala en otro entorno virtual para que sus
  dependencias no alteren el conjunto auditado.
- Validar la coherencia del JSON, los códigos de salida y los conteos.
  Python debe cubrir exactamente cada paquete y versión del inventario,
  incluido pip, sin paquetes omitidos. Todo aviso Python bloquea, tenga o no
  una versión corregida. No hay excepciones ni ignore-vuln.
- Las tres auditorías intentan producir evidencia aunque una encuentre
  vulnerabilidades. El gate final exige que las tres hayan tenido éxito;
  una auditoría omitida, incompleta o fallida no aprueba el job.
- Guardar los informes e inventario en artefactos del workflow (14 días).
  No se corrigen dependencias automáticamente.

La alerta de Pillow documentada en
`docs/DEPENDENCIAS_PILLOW_CVE_2026_137940.md` sigue bloqueando el gate
Python hasta que pueda resolverse. El control no certifica por sí solo
el sistema operativo ni las bibliotecas nativas de la imagen Docker.
Antes de publicar, probar la imagen candidata y exigir los checks
correspondientes mediante protección de la rama main.

## REM-09.F — Inventario real de producción

La preparación de Python utiliza también las constraints exactas
`backend/requirements-production-constraints.txt`. El inventario del
entorno de auditoría debe coincidir con ese archivo, incluido pip.
Un gate complementario verifica la misma igualdad ejecutando pip list
en la imagen de producción recién construida, con red deshabilitada.
Si falta, sobra o cambia una dependencia, no se aprueba la evidencia.
