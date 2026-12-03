# 01 · Objetivo y alcance

## Problema

En Hermes oficial, los subagentes que lanza `delegate_task` se ejecutan en el entorno de su agente padre. Con el backend Docker comparten el contenedor del padre: las operaciones concurrentes (`cd`, variables de entorno, escrituras en la misma ruta) colisionan, y todos los subagentes tienen el mismo entorno y las mismas herramientas.

## Uso mixto con ciberseguridad

El sistema se usa también para ciberseguridad autorizada (pentesting, validación de hallazgos, auditoría). Para ese uso el aislamiento no basta: hace falta controlar adónde llega la red, qué se aprueba, cómo se para todo y cómo se audita. Ver [10](10-uso-mixto-ciberseguridad.md).

## Objetivo

Que cada subagente se ejecute en un **contenedor efímero por tarea**, con una imagen, unas tools, unos MCPs, una red y unos recursos fijados por el usuario en un **contrato**, sin cambiar lo que funciona bien en Hermes.

## Dentro del alcance

- Ejecución de subagentes en contenedores efímeros (F-001).
- Contratos de subagente y su aplicación (F-002, F-003, F-004, F-008).
- Ciclo de vida automático de MCPs (F-005).
- Intercambio de ficheros entre agente y subagente (F-006).
- Control de concurrencia (F-007).
- Imagen slim (F-009).
- Control para uso mixto con ciberseguridad: engagements, auditoría, egreso controlado, argumentos MCP fijados y aprobación por tool (F-011 a F-015, [10](10-uso-mixto-ciberseguridad.md)).
- Mecanismos de la comunidad que exijan tocar el core ([09](09-mecanismos-de-la-comunidad.md)).

## Fuera del alcance

- El bucle del agente, el sistema de contexto, la memoria y el Kanban: se mantienen como en upstream.
- La definición de agentes, subagentes, imágenes y MCPs concretos: pertenece a DOckerAI.
- Coordinación de sesiones largas, almacén de hechos, planificación por eventos, subagentes de seguridad y evals: pertenecen a DOckerAI. El fork solo aporta el control que exige el core.
- Todo lo que pueda resolverse con plugins, skills o configuración: pertenece a DOckerAI.

## Principio rector

**El LLM decide qué hacer; el código determinista decide cómo se ejecuta.** El modelo elige el tipo de subagente y la tarea. Todo lo demás (imagen, montajes, red, límites, arranque y parada) lo resuelve el runner a partir de la configuración.

## Suposición de mayor riesgo

Que `delegate_task` puede lanzar un contenedor efímero por tarea apoyándose en `register_task_env_overrides()` (el mecanismo que upstream ya usa para imágenes por tarea en entornos de RL y benchmark) sin reescribir el bucle de delegación. Se valida antes de cualquier otro trabajo: ver [procedimiento 07](procedure/07-validacion-inicial.md).
