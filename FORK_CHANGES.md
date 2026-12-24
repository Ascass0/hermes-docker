# FORK_CHANGES

Upstream base: NousResearch/hermes-agent @ 064c0c9df2d1df27a813b5978bcd11fd757dcb2d (v1.1.0)
Última sincronización: 2026-12-24 (tag: upstream-sync-20261224)

Formato de cada entrada: ver fork/docs/05-registro-de-divergencias.md

## F-001 · Runner de contenedores efímeros por tarea

- Estado: implementada
- Flag: delegation.container_runner.enabled (desactivado por defecto)
- Motivación: upstream comparte el contenedor del padre entre subagentes y solo permite sobreescribir imagen y cwd por tarea; red, etiquetas, runtime y destrucción por tarea no son configurables, así que hace falta código en el bucle de creación y cierre del hijo (con enganches mínimos, ver informe de validación)
- Origen: propio
- Ficheros de upstream modificados:
  - `agent/subagents/child_run.py` (+4 líneas): un enganche en `_ChildRun.seed_workspace` (`bind_child_sandbox`) y otro en `_ChildRun.cleanup` (`release_child_sandbox`); inertes con el flag desactivado
  - `tools/user_device/dispatch.py` y `tools/connectors/gateway/files.py` (+3 y +4 líneas): rechazan el argumento `device` de un subagente con contenedor (AC-15); sin él, el subagente actuaría en el ordenador del usuario o en una máquina SSH
  - `hermes_cli/config_runtime_keys.py` (+1 línea): la clave `delegation.container_runner` en `CORE_RUNTIME_KEYS`
- Ficheros nuevos:
  - paquete `tools/container_runner/` (config, contract, capacity, labels, docker_args, docker_cli, registry, verify, lifecycle, sandbox, policy, hooks, reaper) y subpaquete `socket_proxy/` (policy, server, request, daemon, pump, routes, __main__); el backend es propio, derivado de `BaseEnvironment`, y se registra como proveedor de terminal por la interfaz pública de plugins de upstream (`TerminalEnvironmentProvider`); no se modifica ningún `terminal_tool*.py` ni `terminal_backends/`
  - `fork/docker/socket-proxy.Dockerfile` y `fork/deploy/` (imagen del proxy y despliegue de referencia: solo el proxy monta el socket del daemon; no se toca ningún fichero de despliegue de upstream)
  - `fork/scripts/fork_evals.sh` (lanzador de los evals con Docker real); el gate `fork/scripts/fork_tests.sh` ya existía y solo se ajusta
- Tests: `tests/fork/container_runner/`; evals con Docker real en `tests/fork/evals/` (solo con `fork/scripts/fork_evals.sh`); `tests/fork/test_retired_names.py` (ADR-006)
- Evals afectados: Ciclo de vida, Aislamiento, Secretos, Red, Reaper, Zombis, Proxy del socket
- Riesgo de conflicto con upstream: medio-alto en `agent/subagents/child_run.py` (solo 4 líneas, pero es un fichero muy activo) y bajo en `hermes_cli/config_runtime_keys.py` (1 línea en un diccionario); el acoplamiento está en la interfaz de `BaseEnvironment`, que vigila un test de contrato
- Notas de sincronización: en cada sync, buscar caminos nuevos por los que una tool salga del sandbox (como `device`); revisar que `device_dispatch` y la transferencia de ficheros de conectores conservan su enganche; revisar que `_ChildRun.seed_workspace` y `_ChildRun.cleanup` conservan los dos enganches y su orden (el de liberación va antes de parar el heartbeat); que `BaseEnvironment` no cambia firmas ni abstractos (el test de contrato fallará si cambian); que `TerminalEnvironmentProvider` mantiene su interfaz; y que `CORE_RUNTIME_KEYS` conserva la clave; en `v1.1.0` upstream movió la delegación a `agent/subagents/` y los backends de terminal a `terminal_backends/` (ver fork/docs/sync/upstream-v1.1.0.md); el proxy del socket no toca upstream, pero depende de la forma de las llamadas de la CLI `docker` a la Engine API (p. ej. `wait` antes de `start`): si una versión nueva de la CLI añade llamadas, los evals del proxy lo detectan

## F-002 · Registro de contratos de subagente

- Estado: propuesto
- Flag: activado junto con F-001
- Motivación: ningún plugin puede abortar el arranque (los errores de carga de plugins se capturan), así que la validación al arrancar necesita un enganche en el núcleo
- Origen: propio
- Ficheros de upstream modificados: previstos: `hermes_cli/main.py`; `gateway/run.py` y `gateway/run_startup.py` si se cubre el gateway
- Ficheros nuevos: previsto: módulo de contratos dentro de `tools/container_runner/` (por determinar)
- Tests: por determinar
- Evals afectados: Contrato
- Riesgo de conflicto con upstream: alto (`hermes_cli/main.py`: 428 commits de upstream en 90 días; `gateway/run_startup.py`: 164); detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-003 · `delegate_task` con enum de tipos

- Estado: propuesto
- Flag: activado junto con F-001
- Motivación: en gran parte puede hacerse con un plugin proveedor de delegación (declara `subagent` y `acceptance` por tarea con enum validado por el núcleo); el modelo ya no elige toolsets y los hijos hoja ya no reciben `delegate_task`; falta llevar el tipo hasta el hijo y, si `acceptance` debe ser obligatorio en el schema, un cambio pequeño
- Origen: propio
- Ficheros de upstream modificados: previstos: `agent/subagents/spawn.py` (`_build_children`) y `tools/delegate_task_tool.py` (`_build_dynamic_schema_overrides`, solo si `acceptance` es obligatorio en el schema)
- Ficheros nuevos: previsto: plugin `plugins/delegation/<nombre>/` (nombre por determinar)
- Tests: por determinar
- Evals afectados: Enum
- Riesgo de conflicto con upstream: alto (la delegación es una zona muy activa de upstream); detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-004 · Filtrado de tools y MCPs por contrato

- Estado: propuesto
- Flag: no declarado en la spec
- Motivación: no existe filtro de tools MCP por agente (solo por servidor y uno fijo en código) y `delegation.inherit_mcp_toolsets` vuelve a añadir los toolsets MCP del padre; el refuerzo en tiempo de llamada sí puede hacerse con un hook `pre_tool_call` de plugin
- Origen: propio
- Ficheros de upstream modificados: previstos: `agent/subagents/spawn.py`, `toolsets.py`; `agent/subagents/toolsets.py` solo si no basta con `delegation.inherit_mcp_toolsets: false`
- Ficheros nuevos: previsto: hook `pre_tool_call` en un plugin (por determinar)
- Tests: por determinar
- Evals afectados: Filtrado
- Riesgo de conflicto con upstream: alto (la delegación y `toolsets.py` son zonas muy activas de upstream); detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-005 · Ciclo de vida de MCPs bajo demanda

- Estado: propuesto
- Flag: no declarado en la spec
- Motivación: upstream ya cubre en buena parte arranque en la primera llamada (`lazy`) y parada por inactividad en stdio; faltan etiquetas `container-runner.*`, borrado del contenedor, propiedad por agente y parada al detenerse el agente, que pueden resolverse con un lanzador propio como `command:` y el reaper de F-001
- Origen: propio
- Ficheros de upstream modificados: ninguno previsto (el ciclo de vida MCP de upstream solo si se exige parada explícita)
- Ficheros nuevos: por determinar (lanzador de MCP en contenedor)
- Tests: por determinar
- Evals afectados: MCP, Reaper
- Riesgo de conflicto con upstream: bajo (ningún fichero de upstream previsto); detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-006 · Artefactos `/input` y `/output` con manifiesto

- Estado: propuesto
- Flag: no declarado en la spec
- Motivación: upstream no tiene nada equivalente (`/input`, `/output`, manifiesto) y sus montajes bind se resuelven en el host, no en el contenedor del agente
- Origen: propio
- Ficheros de upstream modificados: previstos: `agent/subagents/spawn.py` (una línea en `_run_single_child`) o `agent/subagents/child_run.py`
- Ficheros nuevos: por determinar
- Tests: por determinar
- Evals afectados: Artefactos, Aislamiento, Reaper
- Riesgo de conflicto con upstream: alto (`agent/subagents/child_run.py` es muy activo), salvo que vaya dentro del enganche de F-001; detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-007 · Proveedor de capacidad

- Estado: propuesto
- Flag: no declarado en la spec
- Motivación: upstream no tiene control global de concurrencia (cada lote crea su pool, sin cola ni métricas de delegación); el permiso se pide dentro del enganche de creación de F-001
- Origen: propio
- Ficheros de upstream modificados: ninguno previsto (el permiso se pide dentro del enganche de creación de F-001)
- Ficheros nuevos: por determinar
- Tests: por determinar
- Evals afectados: Capacidad
- Riesgo de conflicto con upstream: bajo (ningún fichero de upstream previsto); detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-008 · Modelo por tipo de subagente

- Estado: propuesto
- Flag: no declarado en la spec
- Motivación: upstream ya permite modelo por tarea a través del proveedor de delegación (`route_task`) y un modelo global para hijos (`delegation.model`); el cambio se limita a leer `model` del contrato desde el proveedor de F-003 (absorbible por configuración)
- Origen: propio
- Ficheros de upstream modificados: ninguno previsto
- Ficheros nuevos: ninguno previsto
- Tests: por determinar
- Evals afectados: ninguno de la tabla del mecanismo (la elección de modelo la valida cada proyecto consumidor con sus evals de calidad)
- Riesgo de conflicto con upstream: bajo (ningún fichero de upstream previsto); detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-009 · Imagen slim

- Estado: propuesto
- Flag: no declarado en la spec
- Motivación: no puede hacerse con configuración: el `Dockerfile` de upstream instala Chromium, ffmpeg y todos los extras y copia TUI, dashboard y webapp; se resuelve con un Dockerfile propio que reutiliza `docker/`
- Origen: propio
- Ficheros de upstream modificados: ninguno previsto
- Ficheros nuevos: previsto: Dockerfile propio (por determinar)
- Tests: por determinar
- Evals afectados: ninguno de la tabla del mecanismo
- Riesgo de conflicto con upstream: bajo (Dockerfile propio; no edita el de upstream); detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-010 · Entornos de ejecución configurables

- Estado: propuesto
- Flag: delegation.execution.enabled
- Motivación: upstream invoca Docker solo por CLI sin `DOCKER_HOST` ni `--runtime` por tarea y sin concepto de varios engines; su abstracción de backends cubre `exec` y parte de `destroy`, no `probe`, `prepare`, `create(spec)`, `collect` ni `list_managed`
- Origen: propio
- Ficheros de upstream modificados: ninguno previsto con la alternativa B (con la A, `terminal_backends/backends.py` y `terminal_backends/docker.py`)
- Ficheros nuevos: por determinar (interfaz `ExecutionBackend` y resolución de engine y runtime)
- Tests: por determinar
- Evals afectados: Entorno por defecto, Runtime, Sin degradación, Disponibilidad, Nivel mínimo, Engine remoto
- Riesgo de conflicto con upstream: bajo con la alternativa B (ningún fichero de upstream); alto con la A (`terminal_backends/docker.py`); detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-011 · Red con egreso controlado

- Estado: propuesto
- Flag: delegation.egress.enabled (requiere F-013 y F-015)
- Motivación: el scope de red solo puede aplicarse donde el runner construye la red del sandbox (F-001); un plugin no controla la creación del contenedor ni su espacio de red
- Origen: propio (inspirado en ARTEX, AGPL-3.0, sin código reutilizado)
- Ficheros de upstream modificados: previstos: el código de creación de contenedores de F-001 (paso previo de la pasarela); sin determinar los ficheros
- Ficheros nuevos: por determinar
- Tests: por determinar
- Evals afectados: Egreso controlado (por definir en este repo)
- Riesgo de conflicto con upstream: medio (creación de contenedores, que también toca F-001)
- Notas de sincronización: —

## F-012 · Política de aprobación por tool en el contrato

- Estado: propuesto
- Flag: delegation.approval.enabled
- Motivación: la política se evalúa antes de cada exec o llamada MCP del subagente; pendiente de revisar el mecanismo de aprobación de upstream: si puede alimentarse desde el contrato, el cambio se reduce a cargar la política en él
- Origen: propio (inspirado en ARTEX, AGPL-3.0, sin código reutilizado)
- Ficheros de upstream modificados: por determinar; ninguno si es un hook del runner
- Ficheros nuevos: por determinar
- Tests: por determinar
- Evals afectados: Aprobación (por definir en este repo)
- Riesgo de conflicto con upstream: bajo si es un hook del runner; medio si se integra en el sistema de aprobación existente
- Notas de sincronización: —

## F-013 · Engagements: espacio de nombres, pausa y parada de emergencia

- Estado: propuesto
- Flag: delegation.engagements.enabled (requiere F-001 y F-007)
- Motivación: la parada actúa sobre contenedores, permisos de capacidad y redes del runner y debe funcionar con el bucle del agente bloqueado; ninguna de las dos cosas es posible desde un plugin
- Origen: propio (inspirado en ARTEX, AGPL-3.0, sin código reutilizado)
- Ficheros de upstream modificados: ninguno previsto (afecta al runner y a F-007)
- Ficheros nuevos: por determinar
- Tests: por determinar
- Evals afectados: Engagements (por definir en este repo)
- Riesgo de conflicto con upstream: bajo
- Notas de sincronización: —

## F-014 · Argumentos MCP fijados por el runner

- Estado: propuesto
- Flag: configuración `mcp_bind`; condicional
- Motivación: solo si la validación inicial demuestra que Hermes no permite fijar argumentos de tools MCP por configuración; si lo permite, cada proyecto consumidor lo configura y esta entrada se retira
- Origen: propio (inspirado en ARTEX, AGPL-3.0, sin código reutilizado)
- Ficheros de upstream modificados: previstos: capa de tools MCP (por determinar)
- Ficheros nuevos: por determinar
- Tests: por determinar
- Evals afectados: MCP (cruce entre engagements)
- Riesgo de conflicto con upstream: medio (capa de tools MCP)
- Notas de sincronización: —

## F-015 · Registro de auditoría por tarea

- Estado: propuesto
- Flag: delegation.audit.enabled (requiere F-001 y F-006)
- Motivación: el runner es el único componente que ve cada docker exec con su comando exacto, código de salida y duración; los logs de sesión de Hermes registran la conversación, no la ejecución
- Origen: propio (inspirado en ARTEX, AGPL-3.0, sin código reutilizado)
- Ficheros de upstream modificados: ninguno previsto
- Ficheros nuevos: por determinar
- Tests: por determinar
- Evals afectados: Auditoría (por definir en este repo)
- Riesgo de conflicto con upstream: bajo
- Notas de sincronización: —
