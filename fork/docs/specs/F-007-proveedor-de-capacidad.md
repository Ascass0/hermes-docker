# F-007 · Proveedor de capacidad

- Estado: aprobada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: —
- Sustituye a: —
- Seguridad: ninguna

## Contexto

- El runner (F-001) crea un contenedor por tarea y necesita un límite de concurrencia.

## Objetivo

- El runner solo crea un contenedor con un permiso de capacidad concedido.

## Fuera de alcance

- La implementación adaptativa por métricas en tiempo real: la interfaz la admite, pero no se implementa ahora.

## Comportamiento

- El runner pide un permiso a un `CapacityProvider` antes de crear un contenedor.
- Implementación inicial `FixedCapacity`: límite por agente, por engine (F-010) y global.
- Cada runtime puede declarar un peso (`weight`, por defecto 1); un sandbox en microVM consume más capacidad que un contenedor.
- Cambiar de implementación no requiere tocar el runner.
- Métricas: permisos concedidos, tareas en cola y tiempo de espera.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Límite de capacidad alcanzado | La tarea espera en cola; no se crea el contenedor | AC-01 |

## Criterios de aceptación

- **AC-01**: SI se alcanza el límite por agente, por engine o global, ENTONCES el runner DEBE dejar la tarea en cola sin crear su contenedor.
- **AC-02**: CUANDO un runtime declara `weight`, `FixedCapacity` DEBE descontar ese peso por cada sandbox.
- **AC-03**: CUANDO concede, encola o libera un permiso, el proveedor DEBE actualizar las métricas de permisos concedidos, tareas en cola y tiempo de espera.

## Notas

- AC-01 corresponde al eval «Capacidad» del [mecanismo](../04-medicion-y-ci.md#evals-del-mecanismo).
- Futuro: implementación adaptativa con CPU, memoria, rate limits del LLM y memoria de GPU, con histéresis.
- Extensión propuesta (borrador, no cambia esta spec hasta aprobarse): límites y estado por engagement, con `paused` y `halted` sin permisos ([F-013](F-013-engagements.md)), y peso de la pasarela de egreso ([F-011](F-011-red-con-egreso-controlado.md)).