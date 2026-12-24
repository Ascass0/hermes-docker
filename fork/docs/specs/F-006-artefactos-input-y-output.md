# F-006 · Artefactos `/input` y `/output`

- Estado: aprobada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: ADR-006
- Sustituye a: —
- Seguridad: entrada externa (contenido de `/output`), datos sensibles (`/input`), aislamiento entre tareas
- Enmienda 2026-12-24: prefijo `container-runner` en lugar del anterior ([ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)); no cambia el sentido de ningún criterio.

## Contexto

- Las rutas de un bind mount se resuelven en el host, no en el contenedor del agente: hace falta un volumen con nombre.

## Objetivo

- Cada tarea recibe su entrada en solo lectura y devuelve al agente un manifiesto de su salida, sin ver los artefactos de otras tareas.

## Fuera de alcance

- Contenedor y ciclo de vida de la tarea: F-001.

## Comportamiento

- Almacenamiento: volumen con nombre `container-runner-artifacts`; sin bind mounts.
- Estructura: `/artifacts/<task-id>/input` y `/artifacts/<task-id>/output`.

| Contenedor | Monta | Modo |
|---|---|---|
| Agente | Volumen completo en `/artifacts` | Lectura y escritura |
| Subagente | `<task-id>/input` en `/input` | Solo lectura |
| Subagente | `<task-id>/output` en `/output` | Lectura y escritura |

- Subrutas con `volume-subpath` (Docker Engine reciente; versión mínima por fijar). Alternativa: un volumen por tarea creado y borrado por el runner.
- Al agente se le devuelve un manifiesto, no el contenido: ruta, tamaño, tipo MIME y SHA-256 de cada fichero de `/output`, más el resumen del subagente.
- El manifiesto se genera cuando el contenedor ha terminado, nunca durante la ejecución.
- Tamaño máximo de salida por tarea, declarado en el contrato.
- Tiempo de vida de los artefactos recogidos; el reaper borra los directorios expirados.
- El contenido de `/output` es dato no confiable.
- `/input` nunca contiene secretos.
- Engines remotos (F-010) con `artifacts: transfer`: el runner crea un volumen por tarea en ese engine, copia `/input` por la API de Docker antes de arrancar, copia `/output` de vuelta con el contenedor terminado (aplicando `max_size` durante la copia) y genera el manifiesto en local. Las reglas anteriores no cambian.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | La salida supera el tamaño máximo del contrato | La tarea falla con un motivo explícito | AC-04 |

## Criterios de aceptación

- **AC-01** [SEG]: CUANDO se crea el sandbox, el runner DEBE montar `/input` en solo lectura y `/output` con escritura, sin acceso a las rutas de otras tareas.
- **AC-02**: CUANDO el contenedor ha terminado, el runner DEBE devolver al agente un manifiesto con ruta, tamaño, tipo MIME y SHA-256 de cada fichero de `/output`.
- **AC-03**: MIENTRAS el contenedor esté en ejecución, el runner NO DEBE generar el manifiesto.
- **AC-04**: SI la salida supera el tamaño máximo del contrato, ENTONCES el runner DEBE marcar la tarea como fallida con un motivo explícito.
- **AC-05**: CUANDO expira el tiempo de vida de unos artefactos, el reaper DEBE borrar sus directorios.
- **AC-06**: SI el engine usa `artifacts: transfer`, ENTONCES el runner DEBE copiar `/input` y `/output`, aplicar `max_size` durante la copia y generar el mismo manifiesto en local.

## Notas

- Verificado con Docker Engine 29.3.1 y `runc`: `/input` de solo lectura, `/output` con escritura y sin acceso a otras tareas ([informe de validación](../validation-report.md#5-prototipo-mínimo-paso-3)).
- AC-01 a AC-04 corresponden al eval «Artefactos»; AC-05 a «Reaper»; AC-06 a «Engine remoto» ([mecanismo](../04-medicion-y-ci.md#evals-del-mecanismo)).
- Extensión propuesta (borrador, no cambia esta spec hasta aprobarse): directorio `audit/` por tarea que el sandbox no monta ([F-015](F-015-registro-de-auditoria.md)); las capturas de red cuentan para `max_size` ([F-011](F-011-red-con-egreso-controlado.md)).