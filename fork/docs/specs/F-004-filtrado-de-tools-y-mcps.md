# F-004 · Filtrado de tools y MCPs por contrato

- Estado: aprobada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: —
- Sustituye a: —
- Seguridad: entrada externa (salida de MCPs), credenciales de MCP

## Contexto

- Con `delegation.inherit_mcp_toolsets` por defecto, upstream vuelve a añadir al subagente los toolsets MCP del agente ([informe de validación](../validation-report.md#42-enganches-por-cambio)).

## Objetivo

- Cada subagente ve solo las tools y las tools MCP que permite su contrato.

## Fuera de alcance

- Arranque y parada de los MCPs: F-005.

## Comportamiento

- Requiere `delegation.inherit_mcp_toolsets: false`.
- Cada subagente ve solo los toolsets de su contrato.
- Ve solo las tools MCP de su `mcp_allow`, definido por tool (`servidor.tool`), no por servidor.
- `mcp_allow` debe ser un subconjunto de los MCPs asignados a su agente.
- Las llamadas MCP salen del contenedor del agente, no del sandbox. Los sandboxes no están en la red de los MCPs.
- La salida de un MCP se trata como dato no confiable.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | `mcp_allow` incluye un MCP no asignado al agente | El contrato es inválido | AC-03 |

## Criterios de aceptación

- **AC-01** [SEG]: CUANDO se crea un subagente, el sistema DEBE darle solo los toolsets de su contrato.
- **AC-02** [SEG]: CUANDO se crea un subagente, el sistema DEBE darle solo las tools MCP listadas en su `mcp_allow`.
- **AC-03** [SEG]: SI `mcp_allow` no es un subconjunto de los MCPs del agente, ENTONCES el registro DEBE declarar el contrato inválido.
- **AC-04** [SEG]: El sandbox de un subagente NO DEBE estar en la red de los MCPs.

## Notas

- AC-01 y AC-02 corresponden al eval «Filtrado» del [mecanismo](../04-medicion-y-ci.md#evals-del-mecanismo).
