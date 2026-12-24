# 03 · Política de upstream

## Objetivo

Recibir las mejoras y, sobre todo, los fixes de seguridad del repositorio oficial sobre el código que se mantiene, sin gastar tiempo ni tokens en el código eliminado.

## Reglas

1. **Remoto `upstream`** apuntando a `NousResearch/hermes-agent`.
2. **Commit base fijado.** Cada sincronización registra el commit o tag de upstream de partida en `FORK_CHANGES.md` y se marca con un tag del fork (`upstream-sync-YYYYMMDD`).
3. **Detección determinista.** Un job de CI programado (semanal) obtiene los commits nuevos y los **filtra por las rutas mantenidas o modificadas** según el [mapa de rutas](06-mapa-de-rutas.md). Los commits que solo tocan rutas eliminadas se descartan.
4. **Clasificación automática.** Los commits cuyo mensaje, etiquetas o PR asociado mencionen seguridad, CVE, hardening, auth, vulnerabilidad o similares generan un **aviso inmediato** y siguen el [procedimiento 02](procedure/02-respuesta-a-fix-de-seguridad.md). El resto se acumula para la sincronización periódica.
5. **Análisis con Claude Code.** Claude Code recibe solo la lista filtrada y su diff, evalúa qué aplica, porta los cambios a una rama y abre un PR con los tests ejecutados. Nunca recibe el historial completo sin filtrar.
6. **Revisión humana** de cada PR de sincronización antes del merge.
7. **Releases de upstream:** se revisan sus notas aunque no haya commits en rutas mantenidas, para detectar cambios de comportamiento o de configuración.

## Plazos

| Tipo | Plazo objetivo |
|---|---|
| Fix de seguridad en ruta mantenida | Lo antes posible; tras el aviso, no se espera a la sincronización periódica |
| Fix de bug en ruta mantenida | Siguiente sincronización periódica |
| Mejora funcional | A criterio, según su valor para el [objetivo](01-objetivo-y-alcance.md) |

## Referencia histórica

La documentación de Hermes describe una campaña real (junio de 2026) que usó dashboards y API servers expuestos sin autenticación para plantar backdoors SSH. Es el tipo de fix que no puede esperar a una actualización manual.
