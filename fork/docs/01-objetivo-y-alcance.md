# 01 · Objetivo y alcance

## Problema

En Hermes oficial, los subagentes que lanza `delegate_task` se ejecutan en el entorno de su agente padre. Con el backend Docker comparten el contenedor del padre: las operaciones concurrentes (`cd`, variables de entorno, escrituras en la misma ruta) colisionan, y todos los subagentes tienen el mismo entorno y las mismas herramientas.

## Objetivo

Una infraestructura reutilizable y de propósito general, adaptación de Hermes, sobre la que otros proyectos (los **proyectos consumidores**) construyen herramientas para buscar vulnerabilidades de forma justificada y reportar hallazgos, solo con autorización. No es un producto final ([ADR-006](producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)).

Para ello cada subagente se ejecuta en un **contenedor efímero por tarea**, con una imagen, unas tools, unos MCPs, una red y unos recursos fijados por el usuario en un **contrato**, sin cambiar lo que funciona bien en Hermes. El aislamiento no basta: hace falta controlar adónde llega la red, qué se aprueba, cómo se para todo y cómo se audita ([10](10-uso-mixto-ciberseguridad.md)).

Un cambio aporta valor si hace el entorno más optimizado, robusto o funcional para los proyectos consumidores. Lo que no aporte valor se elimina ([07](07-purga.md)).

## Dentro del alcance

- Mecanismos, formatos y esquemas: contratos de subagente (F-002, F-003, F-004, F-008), hallazgos y evidencia.
- Runner de contenedores efímeros (F-001), proxy del socket y control en tiempo real de los contenedores.
- Ciclo de vida automático de MCPs (F-005), intercambio de ficheros (F-006) y control de concurrencia (F-007).
- Imagen publicada (F-009); sus arquitecturas se deciden según lo que necesiten los proyectos consumidores.
- Control para uso en ciberseguridad: engagements, auditoría y formato de su registro, egreso controlado, argumentos MCP fijados y aprobación por tool (F-011 a F-015, [10](10-uso-mixto-ciberseguridad.md)).
- ADR de diseño y evals de esos mecanismos.
- Mecanismos de la comunidad que sean genéricos ([09](09-mecanismos-de-la-comunidad.md)).

## Fuera del alcance

- El bucle del agente, el sistema de contexto, la memoria y el Kanban: se mantienen como en upstream.
- En cada proyecto consumidor: contratos, subagentes, imágenes, MCPs y skills concretos; despliegue, scope y datos de cada engagement; evals de calidad; almacén de hechos; coordinación de sesiones largas; planificación por eventos; visores y análisis del registro de auditoría.

Un mecanismo genérico va en este repo, fuera del core si es posible (plugin, skill o configuración); lo concreto de un caso de uso va en el proyecto consumidor.

## Interfaz pública

La configuración, los formatos, las etiquetas y la imagen que usan los proyectos consumidores son interfaz pública: un cambio incompatible se declara en el changelog. La forma de instalar el fork como librería se decidirá aparte.

## Principio rector

**El LLM decide qué hacer; el código determinista decide cómo se ejecuta.** El modelo elige el tipo de subagente y la tarea. Todo lo demás (imagen, montajes, red, límites, arranque y parada) lo resuelve el runner a partir de la configuración.

## Suposición de mayor riesgo

Que `delegate_task` pudiera lanzar un contenedor efímero por tarea sin reescribir el bucle de delegación. La [validación inicial](procedure/07-validacion-inicial.md) lo comprobó; el sandbox es un backend de terminal propio del fork ([ADR-004](producto/ADR-004-el-sandbox-por-tarea-es-un-backend-propio-del-fork.md)).
