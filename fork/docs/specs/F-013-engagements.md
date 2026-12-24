# F-013 · Engagements: espacio de nombres, pausa y parada de emergencia

- Estado: borrador
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: ADR-002, ADR-006
- Sustituye a: —
- Seguridad: autenticación (quién puede parar o reanudar), datos sensibles (separación entre clientes), acceso al daemon de Docker
- Enmienda 2026-12-24: prefijo `container-runner` y «proyectos consumidores» ([ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)); no cambia el sentido de ningún criterio.

## Contexto

- Un engagement es el espacio de nombres de un trabajo con identidad propia (cliente, auditoría, proyecto). Lo crea un humano; el modelo no lo elige ni lo ve como parámetro.
- La parada actúa sobre contenedores, permisos de capacidad y redes creados por el runner y debe funcionar con el bucle del agente bloqueado: un plugin no puede hacer ninguna de las dos cosas, por eso es core.
- Contexto de la serie: [10](../10-uso-mixto-ciberseguridad.md), [ADR-002](../producto/ADR-002-el-scope-de-un-engagement-es-una-propiedad-de-la-red.md).

## Objetivo

- Todo lo que crea el runner lleva el engagement de su tarea y un humano puede pausarlo o pararlo por completo sin pasar por el proceso del agente.

## Fuera de alcance

- Definir qué es un cliente o cómo se crea un engagement en el almacén de un proyecto consumidor.
- El scope de red: F-011.

## Comportamiento

- Flag: `delegation.engagements.enabled` (por defecto `false`). Requiere F-001 y F-007.
- Cada tarea delegada hereda el engagement activo de su agente (perfil o tarjeta del Kanban), resuelto por código.
- Etiqueta nueva en F-001: `container-runner.engagement=<id>`. Se aplica también a MCPs (F-005), pasarelas de egreso (F-011) y volúmenes por tarea.
- Estados: `active`, `paused`, `halted`.

| Estado | Efecto |
|---|---|
| `paused` | F-007 deja de conceder permisos del engagement; los sandboxes en curso se congelan con `docker pause`; al reanudar se descongelan |
| `halted` | Se revocan los permisos, se eliminan los contenedores con la etiqueta **en todos los engines** y se cortan las pasarelas de egreso. Las tareas terminan con estado `halted` y motivo. Irreversible para las tareas en curso |

- El estado se persiste: un engagement `halted` sigue así tras reiniciar el agente o el host.
- Control fuera de banda: `hermes-fork engagement {pause|resume|halt} <id>` habla directamente con el proxy del socket y el almacén de estado del runner, sin pasar por el proceso del agente.
- Si un runtime no soporta `docker pause` (se verifica con `runsc` y `kata`), `pause` se reduce a no conceder permisos nuevos y el estado se informa como `paused (draining)`; no se degrada en silencio.
- Métricas: tareas activas por engagement y tiempo desde `halt` hasta cero contenedores.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | El proceso del agente está colgado o el LLM no responde | `halt` y `pause` funcionan igual | AC-03 |
| FM-02 | Un engine del catálogo no responde durante `halt` | El `halt` no se da por completado; se informa qué engine queda y el engagement sigue `halted` sin conceder permisos | AC-10 |
| FM-03 | El runtime no soporta `docker pause` | `paused (draining)`: sin permisos nuevos, sin congelar | AC-06 |
| FM-04 | Reinicio del agente o del host con un engagement `halted` | Sigue `halted`; no concede permisos | AC-05 |

## Criterios de aceptación

- **AC-01**: MIENTRAS `delegation.engagements.enabled` sea `false`, las llamadas a Docker DEBEN ser idénticas a F-001, sin la etiqueta `container-runner.engagement`.
- **AC-02** [SEG]: CUANDO se crea un contenedor, una pasarela, un MCP o un volumen de una tarea, el runner DEBE etiquetarlo con `container-runner.engagement`.
- **AC-03** [SEG]: CUANDO se ejecuta `halt` con el proceso del agente congelado (`SIGSTOP`), el sistema DEBE eliminar igualmente los contenedores del engagement.
- **AC-04** [SEG]: CUANDO se ejecuta `halt` con N sandboxes en dos engines, el sistema DEBE dejar cero contenedores etiquetados en menos de 30 s.
- **AC-05** [SEG]: SI un engagement está `halted`, ENTONCES el sistema NO DEBE conceder permisos tras reiniciar el agente.
- **AC-06**: SI el runtime no soporta `docker pause`, ENTONCES `pause` DEBE informar `paused (draining)` y no conceder permisos nuevos.
- **AC-07**: MIENTRAS un engagement esté `paused`, F-007 NO DEBE conceder permisos de ese engagement y los sandboxes en curso DEBEN estar congelados.
- **AC-08**: CUANDO una tarea termina por `halt`, el runner DEBE devolver el estado `halted` con motivo explícito.
- **AC-09** [SEG]: El modelo NO DEBE poder elegir ni cambiar el engagement de una tarea.
- **AC-10** [SEG]: SI un engine no responde durante `halt`, ENTONCES el sistema DEBE informar qué engine queda pendiente, no conceder permisos al engagement y reintentar la limpieza.

## Notas

- Pregunta abierta 1: el runner corre en el contenedor del agente. El estado del engagement DEBE ser escribible solo por el CLI y no por el proceso del agente; decidir dónde vive (servicio fuera del contenedor del agente o fichero que el agente monta de solo lectura) en la validación.
- Pregunta abierta 2: `docker pause` y timeouts: un sandbox congelado no debe consumir su timeout.
- Modifica F-001 (etiqueta), F-002 (claves bloqueadas) y F-007 (estado por engagement).
- Riesgo de conflicto con upstream: bajo. Afecta al runner y a F-007, no al bucle.
