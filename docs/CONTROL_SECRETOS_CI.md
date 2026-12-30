# Control bloqueante de secretos

El job `Gitleaks - controles de secretos` escanea con reglas de stock una
copia aislada de los archivos versionados y nuevos no ignorados. En CI,
la copia refleja el checkout de Git. No se examinan los archivos locales
ignorados (como configuraciones de desarrollo), ni se suben informes crudos.
El escáner está fijado por digest y se ejecuta sin red.

También analiza versiones completas de archivos agregados, modificados o
con cambio de tipo en cada commit alcanzable desde HEAD posterior a
`26f54c1ef725c36afbe19d0a1b71c9f6c4711d22`. Esto incluye cambios en ramas
fusionadas, aunque una versión problemática se haya eliminado posteriormente.
Se deduplican las versiones por ruta y blob. La ausencia de la baseline,
historial superficial, error Git o fallo del escáner impiden certificar.

La baseline es el cierre de la auditoría histórica original, que registró
siete alertas de material sintético. Consultar
`docs/SEGURIDAD_SECRETOS_HISTORICOS.md`. No se reescribe el historial, no se
habilitan excepciones de Gitleaks y no se cambia la baseline automáticamente.
La auditoría histórica completa permanece como evidencia separada; no
equivale a un historial sin alertas. Cualquier cambio de baseline requiere
una nueva revisión integral documentada.

El control positivo usa un valor sintético no utilizable, generado de forma
efímera. Si el control no se detecta, el resultado es un error de herramienta.
Códigos: 0 sin hallazgos, 23 con hallazgos, 2 error/incompleto.

Este flujo no despliega ni hace push. Para que bloquee fusiones, configurar
el job como check requerido en la protección de main cuando se publique la
rama. La automatización no reemplaza la revisión de credenciales reales ni
el procedimiento formal de rotación.
