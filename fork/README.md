# hermes-docker

Fork de [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) adaptado para ejecutar subagentes en contenedores Docker efímeros definidos por contrato. Es la base de ejecución de [DOckerAI](https://github.com/Ascass0/DOckerAI/blob/main/README.md).

## Objetivo

Cambiar **solo** lo que no puede resolverse con plugins, skills o configuración: la forma en que Hermes delega trabajo en subagentes. Todo lo demás (Agent Manager, contexto, memoria, Kanban, formato de resultado) se mantiene y se sincroniza con upstream.

## Qué cambia respecto a upstream

| ID | Cambio | Especificación |
|---|---|---|
| F-001 | Runner de contenedores efímeros por tarea | [§ F-001](docs/02-cambios-sobre-upstream.md#f-001--runner-de-contenedores-efímeros-por-tarea) |
| F-002 | Registro de contratos de subagente | [§ F-002](docs/02-cambios-sobre-upstream.md#f-002--registro-de-contratos-de-subagente) |
| F-003 | `delegate_task` con enum de tipos | [§ F-003](docs/02-cambios-sobre-upstream.md#f-003--delegate_task-con-enum-de-tipos) |
| F-004 | Filtrado de tools y MCPs por contrato | [§ F-004](docs/02-cambios-sobre-upstream.md#f-004--filtrado-de-tools-y-mcps-por-contrato) |
| F-005 | Ciclo de vida de MCPs bajo demanda | [§ F-005](docs/02-cambios-sobre-upstream.md#f-005--ciclo-de-vida-de-mcps-bajo-demanda) |
| F-006 | Artefactos `/input` y `/output` con manifiesto | [§ F-006](docs/02-cambios-sobre-upstream.md#f-006--artefactos-input-y-output) |
| F-007 | Proveedor de capacidad | [§ F-007](docs/02-cambios-sobre-upstream.md#f-007--proveedor-de-capacidad) |
| F-008 | Modelo por tipo de subagente | [§ F-008](docs/02-cambios-sobre-upstream.md#f-008--modelo-por-tipo-de-subagente) |
| F-009 | Imagen slim | [§ F-009](docs/02-cambios-sobre-upstream.md#f-009--imagen-slim) |
| F-010 | Entornos de ejecución configurables: engine, runtime OCI y nivel de aislamiento por contrato | [§ F-010](docs/02-cambios-sobre-upstream.md#f-010--entornos-de-ejecución-configurables) |

Cada cambio va detrás de un flag de configuración y tiene tests que lo verifican.

## Documentación

| Documento | Contenido |
|---|---|
| [01 · Objetivo y alcance](docs/01-objetivo-y-alcance.md) | Qué es y qué no es el fork |
| [02 · Cambios sobre upstream](docs/02-cambios-sobre-upstream.md) | Especificación de cada cambio |
| [03 · Política de upstream](docs/03-politica-upstream.md) | Cómo se sigue al repositorio oficial |
| [04 · Medición y CI](docs/04-medicion-y-ci.md) | Tests, evals del mecanismo e integración con DOckerAI |
| [05 · Registro de divergencias](docs/05-registro-de-divergencias.md) | Formato de `FORK_CHANGES.md` |
| [06 · Mapa de rutas](docs/06-mapa-de-rutas.md) | Rutas de upstream mantenidas, modificadas y eliminadas |
| [07 · Purga](docs/07-purga.md) | Estrategia de eliminación de código |
| [08 · Licencias y marcas](docs/08-licencias-y-marcas.md) | Obligaciones legales |
| [09 · Mecanismos de la comunidad](docs/09-mecanismos-de-la-comunidad.md) | Criterio para integrar mejoras de la comunidad |
| [Informe de validación](docs/validation-report.md) | Entregable de la validación inicial: línea base, localización en el código y decisión |
| [Mapa de rutas](upstream-paths.yaml) | Clasificación de las rutas de upstream (primer borrador) |

### Procedimientos

| Procedimiento | Cuándo se usa |
|---|---|
| [01 · Sincronización con upstream](docs/procedure/01-sincronizacion-upstream.md) | Sincronización periódica |
| [02 · Respuesta a un fix de seguridad](docs/procedure/02-respuesta-a-fix-de-seguridad.md) | Upstream publica un fix de seguridad |
| [03 · Añadir un cambio al fork](docs/procedure/03-anadir-cambio-al-fork.md) | Nuevo cambio en el core |
| [04 · Integrar un mecanismo de la comunidad](docs/procedure/04-integrar-mecanismo-comunidad.md) | Portar una mejora de la comunidad |
| [05 · Purga de módulos](docs/procedure/05-purga-de-modulos.md) | Eliminar un área de código |
| [06 · Publicación de imagen](docs/procedure/06-publicacion-de-imagen.md) | Publicar una versión |
| [07 · Validación inicial](docs/procedure/07-validacion-inicial.md) | Primer paso del proyecto |

## Estado

Fase 0: [validación inicial](docs/procedure/07-validacion-inicial.md) completa, pendiente de la decisión de Gorka sobre el resultado propuesto ([informe, sección 7](docs/validation-report.md#7-resultado-propuesto-y-decisión)).
