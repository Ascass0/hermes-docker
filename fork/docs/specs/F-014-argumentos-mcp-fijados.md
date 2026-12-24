# F-014 · Argumentos MCP fijados por el runner

- Estado: borrador
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: ADR-002, ADR-006
- Sustituye a: —
- Seguridad: datos sensibles (mezcla de datos entre engagements), entrada externa (argumentos del modelo)
- Enmienda 2026-12-24: las responsabilidades externas pasan a «proyectos consumidores» ([ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)); no cambia el sentido de ningún criterio.

## Contexto

- Un MCP de estado de un proyecto consumidor necesita el engagement en cada llamada. Si lo elige el modelo, se mezclan datos entre engagements (clientes distintos) por error o por inyección.
- Condición: este cambio se implementa **solo** si la validación inicial demuestra que Hermes no permite fijar argumentos de tools MCP desde la configuración. Si upstream lo permite, se resuelve en el proyecto consumidor con configuración y esta spec se sustituye.

## Objetivo

- El modelo no puede elegir ni ver los argumentos de identidad de una llamada MCP: los fija el runner.

## Fuera de alcance

- Los MCP cuyos argumentos no son de identidad.

## Comportamiento

- Sin `mcp_bind` configurado, el comportamiento es el de upstream. Requiere F-013.

```yaml
# configuración del agente
mcp_bind:
  state.*:
    engagement: ${engagement}     # resuelto por el runner (F-013)
    task_id: ${task_id}
    subagent: ${subagent}
```

- Los argumentos fijados se eliminan del schema que ve el modelo y el runner los sobrescribe en cada llamada.
- Si el modelo los envía igualmente, se descartan y se registra.
- Variables disponibles: `engagement`, `task_id`, `subagent`, `agent`. Ninguna procede del modelo.
- Clave bloqueada: un contrato no puede quitar un binding definido por el agente.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | El modelo envía un argumento fijado | Se descarta y se registra; la llamada usa el valor del runner | AC-02 |
| FM-02 | Una variable no se puede resolver | La llamada falla; no se envía sin el argumento | AC-05 |

## Criterios de aceptación

- **AC-01** [SEG]: El schema de la tool que ve el modelo NO DEBE contener los argumentos fijados.
- **AC-02** [SEG]: SI el modelo envía un argumento fijado, ENTONCES el runner DEBE descartarlo, registrarlo y usar el valor del runner.
- **AC-03** [SEG]: CUANDO dos engagements son concurrentes, un MCP de prueba NO DEBE mostrar datos cruzados entre ellos.
- **AC-04** [SEG]: SI un contrato intenta quitar un binding del agente, ENTONCES el registro DEBE rechazarlo.
- **AC-05**: SI una variable de un binding no se puede resolver, ENTONCES el runner DEBE fallar la llamada sin enviarla.

## Notas

- Modifica F-002 (clave bloqueada `mcp_bind`).
- Riesgo de conflicto con upstream: medio (capa de tools MCP).
