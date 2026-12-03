# F-003 · `delegate_task` con enum de tipos

- Estado: aprobada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: —
- Sustituye a: —
- Seguridad: entrada externa (argumentos del modelo)

## Contexto

- Upstream ya cumple dos requisitos: el modelo no elige toolsets y, con `delegation.max_spawn_depth: 1` (por defecto), ningún subagente recibe `delegate_task`.
- El schema de upstream solo marca `goal` como obligatorio ([informe de validación](../validation-report.md#42-enganches-por-cambio)).

## Objetivo

- El modelo solo puede delegar en tipos de subagente permitidos, descritos por su contrato y con un criterio de aceptación.

## Fuera de alcance

- Elegir toolsets, engine o runtime desde el modelo.

## Comportamiento

- Flag: activado junto con F-001.
- El schema de `delegate_task` se genera dinámicamente a partir de los contratos permitidos para el agente.
- El campo `subagent` es un enum.
- La descripción de la tool incluye, para cada tipo, su `description`, `capabilities` y `cannot`.
- El modelo no elige toolsets: los fija el contrato.
- `acceptance` (criterio de aceptación verificable) es obligatorio; se valida al enrutar la tarea o con un cambio pequeño en el schema.
- Los subagentes no reciben `delegate_task`: la jerarquía es de dos niveles.
- El enum y la descripción por tipo caben en un proveedor de delegación.

```python
delegate_task(tasks=[
    {"subagent": "validator-python",
     "goal": "...",
     "context": "...",
     "acceptance": "..."}
])
```

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | El modelo pide un tipo de subagente inexistente | Se rechaza la llamada | AC-01 |
| FM-02 | Falta `acceptance` | Se rechaza la llamada | AC-02 |

## Criterios de aceptación

- **AC-01** [SEG]: SI `subagent` no es un tipo permitido para el agente, ENTONCES `delegate_task` DEBE rechazar la llamada.
- **AC-02**: SI una tarea no incluye `acceptance`, ENTONCES `delegate_task` DEBE rechazarla.
- **AC-03**: CUANDO se genera el schema, `delegate_task` DEBE describir cada tipo permitido con su `description`, `capabilities` y `cannot`.
- **AC-04**: El schema de `delegate_task` NO DEBE exponer toolsets, engine ni runtime.
- **AC-05**: CUANDO se crea un subagente, el sistema NO DEBE darle `delegate_task`.

## Notas

- AC-01 corresponde al eval «Enum» del [mecanismo](../04-medicion-y-ci.md#evals-del-mecanismo).
