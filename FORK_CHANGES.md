# FORK_CHANGES

Upstream base: NousResearch/hermes-agent @ 8719a66ef8e7e2a1bd705d595767874c66fd8a48
Tag: upstream-base-20261109
Última sincronización: 2026-11-09

Formato de cada entrada: ver fork/docs/05-registro-de-divergencias.md

## F-001 · Runner de contenedores efímeros por tarea

- Estado: en desarrollo
- Flag: delegation.container_runner.enabled
- Motivación: upstream comparte el contenedor del padre entre subagentes y solo permite sobreescribir imagen y cwd por tarea; red, etiquetas, runtime y destrucción por tarea no son configurables, así que hace falta código en el bucle de creación y cierre del hijo (con enganches mínimos, ver informe de validación)
- Origen: propio
- Ficheros de upstream modificados: `tools/delegate_tool_child_run.py` (dos enganches de dos líneas en `_ChildRun.seed_workspace` y `_ChildRun.cleanup`); `hermes_cli/config_runtime_keys.py` (una entrada en `CORE_RUNTIME_KEYS`)
- Ficheros nuevos: `tools/container_runner/` (`__init__.py`, `config.py`, `policy.py`, `lifecycle.py`, `verify.py`)
- Tests: `tests/tools/test_container_runner.py` y `tests/integration/test_container_runner_docker.py`
- Evals afectados: Ciclo de vida, Aislamiento, Secretos, Red, Reaper, Zombis, Entorno por defecto
- Riesgo de conflicto con upstream: alto (`tools/delegate_tool_child_run.py`: 62 commits de upstream en 90 días; `hermes_cli/config_runtime_keys.py`: 8, riesgo bajo)
- Notas de sincronización: si upstream reordena `seed_workspace` o `cleanup`, el enganche de creación va después de sembrar el cwd y el alias del hijo (si va antes, `record_session_cwd` pisa el cwd del sandbox) y el de destrucción después de `_detach_child` y antes de `_close_child`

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
- Ficheros de upstream modificados: previstos: `tools/delegate_tool.py` (`_build_children`; `_build_dynamic_schema_overrides` solo si `acceptance` es obligatorio en el schema)
- Ficheros nuevos: previsto: plugin `plugins/delegation/<nombre>/` (nombre por determinar)
- Tests: por determinar
- Evals afectados: Enum
- Riesgo de conflicto con upstream: alto (`tools/delegate_tool.py`: 123 commits de upstream en 90 días); detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-004 · Filtrado de tools y MCPs por contrato

- Estado: propuesto
- Flag: no declarado en la spec
- Motivación: no existe filtro de tools MCP por agente (solo por servidor y uno fijo en código) y `delegation.inherit_mcp_toolsets` vuelve a añadir los toolsets MCP del padre; el refuerzo en tiempo de llamada sí puede hacerse con un hook `pre_tool_call` de plugin
- Origen: propio
- Ficheros de upstream modificados: previstos: `tools/delegate_tool.py`, `toolsets.py`; `tools/delegate_tool_toolsets.py` solo si no basta con `delegation.inherit_mcp_toolsets: false`
- Ficheros nuevos: previsto: hook `pre_tool_call` en un plugin (por determinar)
- Tests: por determinar
- Evals afectados: Filtrado
- Riesgo de conflicto con upstream: alto (`tools/delegate_tool.py`: 123 commits en 90 días; `toolsets.py`: 73); detalle en el informe de validación, sección 6
- Notas de sincronización: —

## F-005 · Ciclo de vida de MCPs bajo demanda

- Estado: propuesto
- Flag: no declarado en la spec
- Motivación: upstream ya cubre en buena parte arranque en la primera llamada (`lazy`) y parada por inactividad en stdio; faltan etiquetas `dockerai.*`, borrado del contenedor, propiedad por agente y parada al detenerse el agente, que pueden resolverse con un lanzador propio como `command:` y el reaper de F-001
- Origen: propio
- Ficheros de upstream modificados: ninguno previsto (`tools/mcp_tool_lifecycle.py` solo si se exige parada explícita)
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
- Ficheros de upstream modificados: previstos: `tools/delegate_tool.py` (una línea en `_run_single_child`) o `tools/delegate_tool_child_run.py`
- Ficheros nuevos: por determinar
- Tests: por determinar
- Evals afectados: Artefactos, Aislamiento, Reaper
- Riesgo de conflicto con upstream: alto (`tools/delegate_tool_child_run.py`: 62 commits en 90 días), salvo que vaya dentro del enganche de F-001; detalle en el informe de validación, sección 6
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
- Evals afectados: ninguno de la tabla del mecanismo (la elección de modelo se valida con evals de DOckerAI)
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
- Ficheros de upstream modificados: ninguno previsto con la alternativa B (con la A, `tools/terminal_tool_backends.py` y `tools/environments/docker.py`)
- Ficheros nuevos: por determinar (interfaz `ExecutionBackend` y resolución de engine y runtime)
- Tests: por determinar
- Evals afectados: Entorno por defecto, Runtime, Sin degradación, Disponibilidad, Nivel mínimo, Engine remoto
- Riesgo de conflicto con upstream: bajo con la alternativa B (ningún fichero de upstream); alto con la A (`tools/environments/docker.py`); detalle en el informe de validación, sección 6
- Notas de sincronización: —
