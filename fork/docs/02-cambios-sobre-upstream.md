# 02 · Cambios sobre upstream

Índice de los cambios del fork. Cada uno tiene un ID estable, un flag de configuración, tests propios, una entrada en `FORK_CHANGES.md` ([formato](05-registro-de-divergencias.md)) y su spec en [`specs/`](specs/).

> Los módulos de upstream implicados en cada cambio se determinaron en la [validación inicial](procedure/07-validacion-inicial.md) y están en el [informe de validación](validation-report.md#42-enganches-por-cambio), con ruta y línea. Los ficheros previstos de cada cambio se registran en `FORK_CHANGES.md` y la clasificación de rutas en el [mapa de rutas](../upstream-paths.yaml).

## Modelo de ejecución (contexto común)

El **bucle del subagente** (llamadas al LLM, interpretación de tool calls, gestión de contexto) corre en el contenedor del agente, como en Hermes oficial. Solo la **ejecución** de las tools (`terminal`, ficheros, `execute_code`) ocurre en el contenedor efímero del subagente, mediante `docker exec`.

Consecuencias:

- El sandbox no contiene credenciales: ni claves del LLM ni tokens de MCP.
- El contexto vuelve al agente de forma nativa.
- La imagen del subagente solo necesita la toolchain de su especialidad.

## Cambios

| ID | Cambio | Flag |
|---|---|---|
| F-001 | [Runner de contenedores efímeros por tarea](specs/F-001-runner-de-contenedores-efimeros.md) | `delegation.container_runner.enabled` |
| F-002 | [Registro de contratos de subagente](specs/F-002-registro-de-contratos.md) | con F-001 |
| F-003 | [`delegate_task` con enum de tipos](specs/F-003-delegate-task-con-enum-de-tipos.md) | con F-001 |
| F-004 | [Filtrado de tools y MCPs por contrato](specs/F-004-filtrado-de-tools-y-mcps.md) | — |
| F-005 | [Ciclo de vida de MCPs bajo demanda](specs/F-005-ciclo-de-vida-de-mcps.md) | — |
| F-006 | [Artefactos `/input` y `/output`](specs/F-006-artefactos-input-y-output.md) | — |
| F-007 | [Proveedor de capacidad](specs/F-007-proveedor-de-capacidad.md) | — |
| F-008 | [Modelo por tipo de subagente](specs/F-008-modelo-por-tipo-de-subagente.md) | — |
| F-009 | [Imagen slim](specs/F-009-imagen-slim.md) | — |
| F-010 | [Entornos de ejecución configurables](specs/F-010-entornos-de-ejecucion-configurables.md) | `delegation.execution.enabled` |
