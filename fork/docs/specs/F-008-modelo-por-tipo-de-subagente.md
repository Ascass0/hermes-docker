# F-008 · Modelo por tipo de subagente

- Estado: aprobada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: —
- Sustituye a: —
- Seguridad: ninguna

## Contexto

- Upstream ya permite elegir el modelo por tarea a través del proveedor de delegación, y un modelo para todos los subagentes (`delegation.model`) ([informe de validación](../validation-report.md#42-enganches-por-cambio)).

## Objetivo

- Cambiar el modelo de un tipo de subagente es configuración del contrato, no código.

## Fuera de alcance

- Elegir qué modelo usar: se valida con evals.
- Tocar upstream: el cambio vive en el proveedor de F-003.

## Comportamiento

- El contrato puede declarar `model` (proveedor y nombre).
- Sin `model`, el subagente usa el modelo del agente.
- Admite modelos locales servidos por Docker Model Runner.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | El contrato no declara `model` | Se usa el modelo del agente | AC-02 |

## Criterios de aceptación

- **AC-01**: CUANDO el contrato declara `model`, el proveedor de delegación DEBE crear el subagente con ese proveedor y modelo.
- **AC-02**: SI el contrato no declara `model`, ENTONCES el subagente DEBE usar el modelo del agente.

## Notas

- `model` es una clave del contrato (F-002).
