# ADR-006 · Herramienta de seguridad de propósito general

- Estado: aceptado
- Fecha: 2026-12-24
- Categoría: producto
- Formato: compacto

## Contexto

- El fork se definía como la base de ejecución de un único proyecto externo, con la ciberseguridad como «uso mixto» ([01](../01-objetivo-y-alcance.md), [10](../10-uso-mixto-ciberseguridad.md)).
- Varios proyectos construirán sobre este repo: nada en él puede depender de uno concreto.
- Buscar vulnerabilidades exige aislamiento, control de lo que ejecuta cada subagente y hallazgos que se puedan justificar.
- El repo es público ([ADR-003](ADR-003-el-repositorio-es-publico.md)).

## Decisión

1. El fork DEBE ser una infraestructura reutilizable y de propósito general, adaptación de Hermes, sobre la que otros proyectos (los **proyectos consumidores**) construyen herramientas para buscar vulnerabilidades de forma justificada y reportar hallazgos, solo con autorización. NO DEBE ser un producto final ni nombrar a ningún proyecto consumidor.
2. Un cambio aporta valor si hace el entorno más optimizado, robusto o funcional para los proyectos consumidores. Lo que no aporte valor a ese fin DEBE eliminarse, con las reglas de [07](../07-purga.md).
3. Son objetivos del fork los contratos de subagente y el control en tiempo real de los contenedores Docker.
4. El fork DEBE aportar: mecanismos, formatos y esquemas (contratos, hallazgos y evidencia), runner, proxy, control en tiempo real, los ADR de su diseño y los evals de esos mecanismos.
5. Cada proyecto consumidor DEBE aportar: contratos, subagentes, imágenes, MCPs y skills concretos, despliegue, scope y datos de cada engagement, evals de calidad, almacén de hechos, coordinación de sesiones largas, planificación por eventos y visores o análisis del registro de auditoría (cuyo formato es del fork).
   - Un mecanismo genérico va en este repo, fuera del core si es posible (plugin, skill o configuración); lo concreto de un caso de uso va en el proyecto consumidor.
   - La imagen publicada y sus arquitecturas son del fork; se deciden según lo que necesiten los proyectos consumidores.
6. El bucle del subagente DEBE seguir en el contenedor del agente; el contenedor de la tarea solo ejecuta comandos.
7. Publicar una versión DEBE depender solo de los tests y evals de este repo. Cada proyecto consumidor ejecuta los suyos al actualizar.
8. La configuración, los formatos, las etiquetas y la imagen que usan los proyectos consumidores son interfaz pública: un cambio incompatible DEBE declararse en el changelog. La forma de instalar el fork como librería se decide aparte.
9. El prefijo técnico del runner y del proxy DEBE ser `container-runner`, y `container_runner_sandbox` el backend de terminal. Sustituye al citado en [ADR-004](ADR-004-el-sandbox-por-tarea-es-un-backend-propio-del-fork.md), [ADR-005](ADR-005-el-runner-solo-llega-a-docker-por-un-proxy-propio-del-socket.md) y el [informe de validación](../validation-report.md), que no se reescriben.

## Rechazado

- Producto final de seguridad en este repo: ataría la infraestructura a un caso de uso y obligaría a mantener subagentes, imágenes y datos.
- Seguir como base de un solo proyecto: los demás proyectos no podrían reutilizarlo sin arrastrar sus decisiones.
- `hermes-sandbox` como prefijo: es el nombre de una imagen oficial de upstream y contradice ADR-003.
- Alias del prefijo anterior: no hay versión publicada que lo use.

## Consecuencias

- **+** Un proyecto nuevo reutiliza aislamiento, contratos y control sin copiar el fork.
- **+** La publicación no depende de repos externos.
- **−** Lo concreto de seguridad no viene incluido: cada proyecto consumidor lo construye.
- **−** ADR-004, ADR-005 y el informe siguen citando el prefijo anterior.
- **riesgo** La interfaz pública queda declarada sin empaquetado decidido → decisión aparte antes de la primera versión que consuman otros.

## Impone

- [script] `tests/fork/test_retired_names.py`, dentro de `commands.test`: los ficheros propios del fork no mencionan el nombre retirado. Excepciones: ADR-004, ADR-005 y el informe de validación. No mira ficheros de upstream.
- [criterio] `revisor-adr` comprueba el reparto de las decisiones 4 y 5 en specs y docs.
