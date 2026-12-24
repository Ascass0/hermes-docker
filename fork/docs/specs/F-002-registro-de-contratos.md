# F-002 · Registro de contratos de subagente

- Estado: aprobada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: ADR-006
- Sustituye a: —
- Seguridad: entrada externa (contratos), claves bloqueadas por el agente
- Enmienda 2026-12-24: el formato del contrato pasa a este repo ([ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)).

## Contexto

- El runner (F-001) necesita, para cada tipo de subagente, un contrato validado que fije imagen, red, montajes, MCPs y límites.
- El formato del contrato y su esquema se definirán en este repo en un cambio posterior; esta spec no se implementa hasta entonces.

## Objetivo

- Los contratos se cargan y validan al arrancar, con imágenes resueltas a digest y sin que una capa inferior amplíe una clave bloqueada.

## Fuera de alcance

- El formato del contrato: se define en un cambio posterior de este repo.
- Exponer los tipos al modelo: F-003.

## Comportamiento

- Flag: activado junto con F-001.
- Carga los contratos (`contract.yaml`) desde las rutas configuradas.
- Los valida contra un esquema al arrancar.
- Resuelve las imágenes a digest mediante un fichero lock (`subagents.lock`).
- Precedencia de configuración: `valores por defecto < contrato del subagente < claves bloqueadas por el agente`.
- Claves bloqueadas: `network`, `mcp_allow`, `mounts`, `image`, `privileged` y, con F-010, `execution`. No pueden ampliarse desde capas inferiores.
- Impedir el arranque exige un enganche en el núcleo: un plugin no puede abortarlo, porque sus errores de carga se registran y se ignoran ([informe de validación](../validation-report.md#42-enganches-por-cambio)).

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Contrato inválido contra el esquema | Impide el arranque con un error que indica fichero y campo | AC-01 |
| FM-02 | Una capa inferior amplía una clave bloqueada | Se rechaza; nunca se corrige en silencio | AC-02 |
| FM-03 | La imagen no tiene digest en `subagents.lock` | El contrato es inválido | AC-03 |

## Criterios de aceptación

- **AC-01** [SEG]: SI un contrato no cumple el esquema, ENTONCES el registro DEBE impedir el arranque con un error que indique el fichero y el campo.
- **AC-02** [SEG]: SI un contrato amplía una clave bloqueada por el agente, ENTONCES el registro DEBE rechazarlo al arrancar, sin corregirlo.
- **AC-03**: CUANDO carga un contrato, el registro DEBE resolver su imagen a digest con `subagents.lock`.
- **AC-04**: CUANDO una clave aparece en varias capas, el registro DEBE aplicar la precedencia `valores por defecto < contrato < claves bloqueadas`.

## Notas

- AC-02 corresponde al eval «Contrato» del [mecanismo](../04-medicion-y-ci.md#evals-del-mecanismo).
- Extensión propuesta (borrador, no cambia esta spec hasta aprobarse): claves bloqueadas `approval` ([F-012](F-012-politica-de-aprobacion.md)), `mcp_bind` ([F-014](F-014-argumentos-mcp-fijados.md)), `network.mode` y `network.capabilities` ([F-011](F-011-red-con-egreso-controlado.md)).