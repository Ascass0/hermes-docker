# hermes-docker

Fork de [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent): infraestructura reutilizable y de propósito general sobre la que otros proyectos (los **proyectos consumidores**) construyen herramientas para buscar vulnerabilidades de forma justificada y reportar hallazgos, solo con autorización. No es un producto final. La decisión está en [ADR-006](docs/producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md).

> Proyecto independiente: no es oficial ni está afiliado a Nous Research. «Hermes» y «Nous Research» son marcas de sus titulares. El código de Hermes es MIT; ver [08](docs/08-licencias-y-marcas.md).

## Objetivo

Ejecutar cada subagente en un contenedor Docker efímero definido por contrato, con hallazgos que se puedan justificar y control en tiempo real de los contenedores. Cada cambio se valora por si hace el entorno más optimizado, robusto o funcional para los proyectos consumidores.

Aquí van los mecanismos genéricos, fuera del core de Hermes si es posible (plugin, skill o configuración); lo concreto de un caso de uso va en el proyecto consumidor ([01](docs/01-objetivo-y-alcance.md)). Lo demás (Agent Manager, contexto, memoria, Kanban) se mantiene y se sincroniza con upstream.

## Qué cambia respecto a upstream

| ID | Cambio | Especificación |
|---|---|---|
| F-001 | Runner de contenedores efímeros por tarea | [F-001](docs/specs/F-001-runner-de-contenedores-efimeros.md) |
| F-002 | Registro de contratos de subagente | [F-002](docs/specs/F-002-registro-de-contratos.md) |
| F-003 | `delegate_task` con enum de tipos | [F-003](docs/specs/F-003-delegate-task-con-enum-de-tipos.md) |
| F-004 | Filtrado de tools y MCPs por contrato | [F-004](docs/specs/F-004-filtrado-de-tools-y-mcps.md) |
| F-005 | Ciclo de vida de MCPs bajo demanda | [F-005](docs/specs/F-005-ciclo-de-vida-de-mcps.md) |
| F-006 | Artefactos `/input` y `/output` con manifiesto | [F-006](docs/specs/F-006-artefactos-input-y-output.md) |
| F-007 | Proveedor de capacidad | [F-007](docs/specs/F-007-proveedor-de-capacidad.md) |
| F-008 | Modelo por tipo de subagente | [F-008](docs/specs/F-008-modelo-por-tipo-de-subagente.md) |
| F-009 | Imagen slim | [F-009](docs/specs/F-009-imagen-slim.md) |
| F-010 | Entornos de ejecución configurables: engine, runtime OCI y nivel de aislamiento por contrato | [F-010](docs/specs/F-010-entornos-de-ejecucion-configurables.md) |
| F-011 | Red con egreso controlado: scope aplicado en L3/L4 y grabación L7 (borrador) | [F-011](docs/specs/F-011-red-con-egreso-controlado.md) |
| F-012 | Política de aprobación por tool en el contrato; fricción y auditoría, no frontera de seguridad (borrador) | [F-012](docs/specs/F-012-politica-de-aprobacion.md) |
| F-013 | Engagements: espacio de nombres, pausa y parada de emergencia (borrador) | [F-013](docs/specs/F-013-engagements.md) |
| F-014 | Argumentos MCP fijados por el runner, condicional (borrador) | [F-014](docs/specs/F-014-argumentos-mcp-fijados.md) |
| F-015 | Registro de auditoría por tarea con hash encadenado (borrador) | [F-015](docs/specs/F-015-registro-de-auditoria.md) |

Cada cambio se implementa detrás de un flag de configuración, con tests que lo verifican.

## Documentación

| Documento | Contenido |
|---|---|
| [01 · Objetivo y alcance](docs/01-objetivo-y-alcance.md) | Qué es y qué no es el fork |
| [02 · Cambios sobre upstream](docs/02-cambios-sobre-upstream.md) | Índice de cambios y modelo de ejecución; una spec por cambio en [`docs/specs/`](docs/specs/) |
| [03 · Política de upstream](docs/03-politica-upstream.md) | Cómo se sigue al repositorio oficial |
| [04 · Medición y CI](docs/04-medicion-y-ci.md) | Tests, evals del mecanismo y criterio de publicación |
| [05 · Registro de divergencias](docs/05-registro-de-divergencias.md) | Formato de `FORK_CHANGES.md` |
| [06 · Mapa de rutas](docs/06-mapa-de-rutas.md) | Rutas de upstream mantenidas, modificadas y eliminadas |
| [07 · Purga](docs/07-purga.md) | Estrategia de eliminación de código |
| [08 · Licencias y marcas](docs/08-licencias-y-marcas.md) | Obligaciones legales |
| [09 · Mecanismos de la comunidad](docs/09-mecanismos-de-la-comunidad.md) | Criterio para integrar mejoras de la comunidad |
| [10 · Control para ciberseguridad](docs/10-uso-mixto-ciberseguridad.md) | Control para pentesting y auditoría autorizados: F-011 a F-015 |
| [ADR-006](docs/producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md) | Objetivo del fork y reparto con los proyectos consumidores |
| [Mecanismos evaluados](COMMUNITY_MECHANISMS.md) | Decisión sobre cada mecanismo de la comunidad |
| [Informe de validación](docs/validation-report.md) | Entregable de la validación inicial: línea base, localización en el código y decisión |
| [Mapa de rutas](upstream-paths.yaml) | Clasificación de las rutas de upstream (primer borrador) |

### Procedimientos

| Procedimiento | Cuándo se usa |
|---|---|
| [01 · Sincronización con upstream](docs/procedure/01-sincronizacion-upstream.md) | Sincronización periódica |
| [02 · Respuesta a un fix de seguridad](docs/procedure/02-respuesta-a-fix-de-seguridad.md) | Upstream publica un fix de seguridad |
| [03 · Añadir un cambio al fork](docs/procedure/03-anadir-cambio-al-fork.md) | Nuevo mecanismo genérico |
| [04 · Integrar un mecanismo de la comunidad](docs/procedure/04-integrar-mecanismo-comunidad.md) | Portar una mejora de la comunidad |
| [05 · Purga de módulos](docs/procedure/05-purga-de-modulos.md) | Eliminar un área de código |
| [06 · Publicación de imagen](docs/procedure/06-publicacion-de-imagen.md) | Publicar una versión |
| [07 · Validación inicial](docs/procedure/07-validacion-inicial.md) | Primer paso del proyecto |

## Estado

- [Validación inicial](docs/procedure/07-validacion-inicial.md) completa ([informe](docs/validation-report.md)).
- F-001 implementada, desactivada por defecto.
- F-002 a F-010 aprobadas, sin implementar.
- F-011 a F-015 en borrador.
