# Procedimiento 01 · Sincronización con upstream

**Cuándo:** periódicamente (semanal, por el job de CI) o a petición.
**Responsable:** Claude Code para el análisis y el port; revisión humana para el merge.

## Pasos

1. **Detección (CI, determinista)**
   1. `git fetch upstream`.
   2. Listar los commits desde el tag `upstream-sync-*` más reciente.
   3. Filtrar por las rutas `kept`, `modified` y `excluded-from-image` del [mapa de rutas](../06-mapa-de-rutas.md).
   4. Clasificar los commits de seguridad. Si hay alguno, lanzar el [procedimiento 02](02-respuesta-a-fix-de-seguridad.md).
   5. Generar `sync-report.md` con la lista filtrada, los diffs y las rutas afectadas.
2. **Análisis (Claude Code)**
   1. Leer `sync-report.md`, `FORK_CHANGES.md` y el mapa de rutas.
   2. Para cada commit: aplicar, adaptar a un F-xxx, o descartar con motivo.
   3. Señalar los cambios de upstream que hagan redundante algún F-xxx.
3. **Port**
   1. Crear la rama `sync/upstream-YYYYMMDD`.
   2. Aplicar los commits (`cherry-pick` o merge) y resolver conflictos en rutas `modified`.
   3. Clasificar las rutas nuevas de upstream en el mapa.
   4. Tras integrar, desactivar en GitHub cada workflow nuevo de upstream (`gh workflow disable <fichero>`): GitHub lo activa al llegar y se ejecutaría en el fork ([CI del fork](../04-medicion-y-ci.md#estado-actual)).
4. **Verificación**
   1. CI completa del fork.
   2. Evals del mecanismo.
5. **Cierre**
   1. Actualizar la cabecera de `FORK_CHANGES.md` (base y fecha).
   2. PR con resumen: aplicados, adaptados, descartados y motivos.
   3. Tras el merge, tag `upstream-sync-YYYYMMDD`.

Cada proyecto consumidor ejecuta sus propios evals al actualizar.

## Criterio de éxito

CI en verde, evals sin regresión y `FORK_CHANGES.md` actualizado.
