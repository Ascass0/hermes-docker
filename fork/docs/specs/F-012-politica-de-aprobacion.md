# F-012 · Política de aprobación por tool en el contrato

- Estado: borrador
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: ADR-002
- Sustituye a: —
- Seguridad: entrada externa (comandos del modelo y su justificación), autenticación (quién aprueba)

## Contexto

- Aporta fricción, visibilidad y auditoría sobre acciones destructivas o ruidosas.
- **No es una frontera de seguridad** ([ADR-002](../producto/ADR-002-el-scope-de-un-engagement-es-una-propiedad-de-la-red.md), decisión 4): el matching por patrón sobre la línea de comandos se evade (`bash -c "$(base64 -d <<< …)"`, binarios renombrados, scripts escritos en `/output` y luego ejecutados). La frontera es F-011 más F-001/F-010.
- Paso previo obligatorio: revisar el mecanismo de aprobación de comandos de upstream. Si puede alimentarse desde el contrato, este cambio se reduce a cargar la política del contrato en él y no se crea uno nuevo.

## Objetivo

- Las acciones que el contrato marca como delicadas esperan una decisión humana antes de ejecutarse, y cada decisión queda auditada.

## Fuera de alcance

- Detectar de forma fiable cualquier comando peligroso.

## Comportamiento

- Flag: `delegation.approval.enabled` (por defecto `false`). Requiere F-001 y F-015.

```yaml
approval:
  default: allow                  # allow | human | deny
  timeout: 10m                    # sin respuesta → deny
  rules:
    - match: { tool: terminal, argv0: [sqlmap, hydra, msfconsole] }
      action: human
    - match: { tool: terminal, pattern: '\b(rm\s+-rf\s+/|mkfs|dd\s+if=)' }
      action: deny
    - match: { tool: mcp, name: "state.finding_verify" }
      action: human
```

- El runner evalúa la política **antes** de cada `exec` o llamada MCP del subagente. Gana la primera regla que coincide.
- `human`: la tarea se bloquea y la solicitud sale por el canal de aprobación de Hermes (CLI o gateway) con engagement, subagente, comando y la justificación del modelo, marcada como no confiable.
- Toda decisión se registra en F-015: `approval.request`, `approval.grant`, `approval.deny`, `approval.timeout`.
- Clave bloqueada: el agente puede endurecer (`default: human`); un contrato no puede relajar una regla del agente.
- `argv0` se compara contra el ejecutable resuelto, no contra el texto. Las imágenes de los subagentes de seguridad no incluyen intérpretes que no necesiten.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | No hay respuesta humana en `timeout` | `deny` | AC-03 |
| FM-02 | El canal de aprobación no está disponible | `deny` | AC-06 |
| FM-03 | Un contrato intenta relajar una regla del agente | Se rechaza al arrancar | AC-04 |

## Criterios de aceptación

- **AC-01**: MIENTRAS `delegation.approval.enabled` sea `false`, el runner NO DEBE evaluar ninguna política.
- **AC-02**: CUANDO varias reglas coinciden, el runner DEBE aplicar la primera.
- **AC-03** [SEG]: SI no hay respuesta en `timeout`, ENTONCES el runner DEBE denegar la acción y registrar `approval.timeout`.
- **AC-04** [SEG]: SI un contrato relaja una regla del agente, ENTONCES el registro DEBE rechazarlo al arrancar.
- **AC-05**: CUANDO se decide una solicitud, el runner DEBE registrar `approval.request` y su resultado en F-015.
- **AC-06** [SEG]: SI el canal de aprobación no está disponible, ENTONCES el runner DEBE denegar la acción.
- **AC-07** [SEG]: CUANDO la acción es `human`, el runner DEBE mostrar la justificación del modelo marcada como no confiable.
- **AC-08**: CUANDO una regla usa `argv0`, el runner DEBE compararlo con el ejecutable resuelto y no con el texto del comando.

## Notas

- Modifica F-002 (clave bloqueada `approval`).
- Riesgo de conflicto con upstream: medio si se integra en el sistema de aprobación existente; bajo si es un hook del runner.
- Debe documentarse en la spec y en el README que no es una frontera de seguridad.
