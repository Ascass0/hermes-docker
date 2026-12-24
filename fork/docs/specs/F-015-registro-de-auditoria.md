# F-015 · Registro de auditoría por tarea

- Estado: borrador
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: ADR-002, ADR-006
- Sustituye a: —
- Seguridad: datos sensibles (datos del objetivo), integridad de la evidencia
- Enmienda 2026-12-24: las responsabilidades externas pasan a «proyectos consumidores» ([ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)); no cambia el sentido de ningún criterio.

## Contexto

- El runner es el único componente que ve cada `docker exec` con su comando exacto, código de salida y duración, además de las decisiones de F-011 y F-012.
- Los logs de sesión de Hermes registran la conversación, no la ejecución real en el sandbox.

## Objetivo

- Cada tarea deja un registro de solo anexado, con hash encadenado, de lo que se ejecutó realmente.

## Fuera de alcance

- Guardar la salida completa de los comandos: se referencia por hash si se guarda como artefacto.
- Visores y análisis del log: proyectos consumidores.

## Comportamiento

- Flag: `delegation.audit.enabled` (por defecto `false`; recomendado `true` con F-013). Requiere F-001 y F-006.
- Log JSON Lines por tarea: `ts`, `engagement`, `task_id`, `subagent`, `event`, `data`.

| Evento | Datos |
|---|---|
| `sandbox.create`, `sandbox.destroy` | imagen por digest, runtime, engine |
| `exec.start` | comando |
| `exec.end` | comando, código de salida, duración, bytes de salida |
| `approval.request`, `approval.grant`, `approval.deny`, `approval.timeout` | F-012 |
| `egress.deny` | F-011: destino, protocolo, versión del scope |
| `engagement.state` | F-013 |

- Cada línea incluye el hash de la anterior. Al cerrar la tarea se añade el hash del manifiesto (F-006).
- Ubicación: fuera del alcance de escritura del sandbox y del modelo; escrito solo por el runner.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | No se puede escribir el log | La tarea no ejecuta más comandos y falla con motivo | AC-05 |
| FM-02 | Una línea del log fue alterada | La verificación de la cadena falla | AC-03 |

## Criterios de aceptación

- **AC-01**: MIENTRAS `delegation.audit.enabled` sea `false`, el runner NO DEBE escribir ningún log de auditoría.
- **AC-02**: CUANDO se ejecuta un `exec`, el runner DEBE registrar exactamente un `exec.start` y un `exec.end`.
- **AC-03** [SEG]: SI una línea del log se altera, ENTONCES la verificación de la cadena DEBE fallar.
- **AC-04** [SEG]: El sandbox NO DEBE poder leer ni escribir el log.
- **AC-05** [SEG]: SI el runner no puede escribir en el log, ENTONCES NO DEBE ejecutar más comandos de la tarea.
- **AC-06**: CUANDO la tarea termina, el runner DEBE añadir al log el hash del manifiesto.
- **AC-07** [SEG]: El log NO DEBE contener la salida completa de los comandos, solo su hash si se guarda como artefacto.

## Notas

- Pregunta abierta 1: la ubicación `/artifacts/<task-id>/audit/` choca con F-006, donde el contenedor del agente monta `/artifacts` en lectura y escritura, y el runner corre en ese contenedor. La cadena de hashes solo detecta la manipulación si su cabeza se ancla fuera del contenedor del agente (servicio aparte o volumen que el agente monta de solo lectura). Decidir en la validación.
- Modifica F-006 (directorio `audit/` que no monta el sandbox).
- Riesgo de conflicto con upstream: bajo.
