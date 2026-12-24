# F-005 · Ciclo de vida de MCPs bajo demanda

- Estado: aprobada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: ADR-006
- Sustituye a: —
- Seguridad: datos sensibles (credenciales de MCP), acceso al daemon de Docker
- Enmienda 2026-12-24: prefijo `container-runner` en lugar del anterior ([ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)); no cambia el sentido de ningún criterio.

## Contexto

- Upstream ya cubre el arranque en la primera llamada (`mcp_servers.<n>.lazy`) y la parada por inactividad de los MCP stdio (`idle_timeout_seconds`).
- Falta: etiquetas, borrado del contenedor, una instancia por agente, parada al detenerse el agente (el CLI no para los MCP al salir) y allowlist de imágenes ([informe de validación](../validation-report.md#42-enganches-por-cambio)).

## Objetivo

- Los MCPs en contenedor de un agente existen solo mientras se usan, con sus credenciales aisladas por agente.

## Fuera de alcance

- Lo que upstream ya cubre (`lazy`, `idle_timeout_seconds`): se reutiliza.

## Comportamiento

- Los MCPs de un agente se declaran en su configuración. El modelo nunca decide qué arrancar.
- Un MCP en contenedor se arranca en la primera llamada a una de sus tools y se para tras `idle_ttl` de inactividad.
- Si el agente se detiene, se paran sus MCPs.
- Etiquetas: `container-runner.managed=1`, `container-runner.kind=mcp`, `container-runner.agent`, `container-runner.mcp`. El reaper limpia los huérfanos.
- Dos agentes que comparten un MCP con credenciales distintas tienen cada uno su instancia.
- Las credenciales de cada MCP tienen el alcance mínimo y se inyectan solo en el contenedor del MCP.
- El arranque pasa por el mismo proxy del socket que F-001, con una allowlist de imágenes MCP declaradas.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | La imagen del MCP no está en la allowlist | No se arranca el MCP | AC-05 |
| FM-02 | El agente se detiene con MCPs vivos | Se paran sus MCPs; el reaper limpia los que queden | AC-03 |

## Criterios de aceptación

- **AC-01**: CUANDO se llama por primera vez a una tool de un MCP en contenedor, el sistema DEBE arrancar ese MCP.
- **AC-02**: CUANDO un MCP pasa `idle_ttl` sin llamadas, el sistema DEBE pararlo y eliminar su contenedor.
- **AC-03**: CUANDO el agente se detiene, el sistema DEBE parar sus MCPs y no DEBEN quedar huérfanos.
- **AC-04** [SEG]: SI dos agentes comparten un MCP con credenciales distintas, ENTONCES el sistema DEBE crear una instancia por agente.
- **AC-05** [SEG]: SI la imagen de un MCP no está en la allowlist, ENTONCES el proxy del socket DEBE rechazar su arranque.
- **AC-06** [SEG]: El sistema DEBE inyectar las credenciales de un MCP solo en el contenedor de ese MCP.

## Notas

- Alternativa a evaluar antes de implementar: el MCP Gateway de Docker, si cubre el arranque bajo demanda, la parada y la limpieza.
- AC-01 a AC-03 corresponden al eval «MCP» del [mecanismo](../04-medicion-y-ci.md#evals-del-mecanismo).
