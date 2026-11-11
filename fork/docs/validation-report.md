# Informe de validación inicial

Entregable del [procedimiento 07](procedure/07-validacion-inicial.md). Cada afirmación lleva su evidencia: comando, ruta y línea. Las rutas son relativas a la raíz del repositorio y las líneas corresponden al commit base salvo que se indique otro.

- **Commit base de upstream:** `8719a66ef8e7e2a1bd705d595767874c66fd8a48` (tag `upstream-base-20261109`; `git rev-parse upstream-base-20261109^{commit}`).
- **Estado:** completo, pendiente de la decisión de Gorka (sección 7).

## 1. Suposición que se valida

`delegate_task` puede lanzar un contenedor efímero por tarea apoyándose en `register_task_env_overrides()` y en el backend Docker existente, sin reescribir el bucle de delegación ([01 · Objetivo y alcance](01-objetivo-y-alcance.md#suposición-de-mayor-riesgo)).

## 2. Entorno y línea base de tests

### Entorno

| Dato | Valor | Evidencia |
|---|---|---|
| Preparación | Flujo de upstream: `scripts/run-in-hermes-env` ejecuta `setup-hermes.sh --runtime-only --test-environment` y PM (con uv) construye el entorno de tests | `CONTRIBUTING.md:187-224`; `scripts/_activation.sh:25-31` |
| Home aislado | `HERMES_HOME=$HOME/hermes-dev-data` y `HERMES_RUNTIME_DIR=$HERMES_HOME/tools`, para no escribir en `~/.hermes` | `website/docs/reference/package-management.md:290-299` |
| Intérprete de tests | Python 3.14.9, pytest 9.1.1 | `scripts/run-in-hermes-env bash -c '"$__HERMES_TEST_PYTHON" -c "import sys,pytest;print(sys.version,pytest.__version__)"'` |
| Extras | `all` (por defecto del entorno de tests): incluye `mcp` y `pty`, que es lo que necesitan F-001 a F-004. El backend Docker usa el binario `docker`, no un extra | `pm/testenv.py:19`; `pyproject.toml:530-561` |
| Docker | Engine 29.3.1, único runtime `runc`, cgroup v2, sin `/dev/kvm` (WSL2) | `docker version`; `docker info`; `ls /dev/kvm` |

### Línea base (suite completa)

Comando, sobre `development` en `17929cefad` (código idéntico al commit base):

```bash
scripts/run_tests.sh --ignore=tests/docker --ignore=tests/e2e/core/upgrade/hosts/test_libc_musl.py
```

Se excluyen `tests/docker/` y `test_libc_musl.py` porque construyen la imagen del agente y lanzan contenedores sin la etiqueta `dockerai.managed=1` en el daemon local (`tests/docker/conftest.py:53-70`; `tests/e2e/core/upgrade/hosts/test_libc_musl.py:81-83`).

| Métrica | Valor |
|---|---|
| Duración | 3541,5 s (59 min) con 16 workers |
| Ficheros | 7390 |
| Tests | 74 108 pasan, 154 fallan, 23 errores, 1027 omitidos |
| Ficheros con fallo | 89 (3 en importación), más 7 inestables que pasan al reintentar |

Fallos preexistentes por área (no se corrigen en el fork): `hermes_cli` 41, `hermes_state` 18, `pm` 13, `scripts` 5, `tools` 4, `gateway` 4, `agent` 1, `ci` 1, `computer_use` 1, `website` 1.

- Ninguno toca delegación, backend Docker de terminal, toolsets ni MCP. Los cuatro de `tests/tools/` son `test_fal_sdk.py` (falta el extra `fal`), `test_termux_api_detection.py`, `test_voice_mode.py` y `test_voice_wsl_pipewire.py`.
- Tres ficheros no se importan por extras no instalados: `keyring` (dos) y `fal_client`.
- Parte de los fallos de `hermes_cli` depende de la máquina: los tests que crean tags en repos temporales fallan con la configuración global `tag.gpgsign=true` (`git config --global --get tag.gpgsign` → `true`; `tests/hermes_cli/test_web_server_git.py`: `Command '['git', 'tag', 'v0']' returned non-zero exit status 1`).
- La suite deja directorios sin seguimiento en la raíz del repo (`default/`, `fixture/`, `owned/`, `p/`, `target/`), con la estructura de un `HERMES_HOME` vacío. Se borran tras cada ejecución (`git status --short` los muestra como `??`).

### Comando de test acotado

Propuesto para `commands.test` en la rama `chore/test-command` (pendiente de Gorka, por tocar `.claude/`): 29 ficheros, 577 tests, 26 s de reloj. Cubre delegación (`test_delegate*.py`, `test_delegation_backends.py`), backend Docker de terminal y entornos por tarea (`test_docker_*.py`, `test_ensure_task_env.py`, `test_base_environment.py`, `test_terminal_plugin_image_override.py`, `test_terminal_env_registry.py`), toolsets y registro (`test_toolsets.py`, `test_registry.py`, `test_model_tools.py`) y MCP (`test_mcp_tool.py`, `test_mcp_lazy_start.py`, `test_mcp_schema_cache.py`, `test_mcp_trust_gating.py`). Todos usan dobles de Docker: no crean contenedores.

## 3. Sincronización base con upstream

Rama `sync/upstream-20261110` (HEAD `49aaa95a22`), subida y **sin integrar**: la integración de una rama `sync/` requiere a Gorka. Las fases 3 a 5 parten de `development` sin esta sincronización; cuando Gorka la integre, cada rama abierta la trae con `mth sync`.

| Dato | Valor | Evidencia |
|---|---|---|
| Base anterior y nueva | `8719a66ef8` → `95fc3e668f` (`upstream/main`) | `git rev-parse upstream/main` |
| Merge | Commit `b326c10441`, sin rebase y sin conflictos | `git log --merges -1 sync/upstream-20261110` |
| Rango | 1300 commits sin merges, 1138 ficheros (+34 162, −3791 líneas) | `git rev-list --no-merges --count 8719a66ef8..95fc3e668f`; `git diff --shortstat 8719a66ef8 95fc3e668f` |
| Filtrado | Ninguno: en esa rama no hay mapa de rutas ni rutas `modified` o `removed`, así que todo cuenta como `kept` ([06 · Mapa de rutas](06-mapa-de-rutas.md)) | `git diff --name-only 8719a66ef8 development | cut -d/ -f1 | sort -u` solo lista `.claude/`, `fork/` y `FORK_CHANGES.md` |
| Aplicados, adaptados, descartados | Todo el rango aplicado por el merge; ninguno adaptado ni descartado, porque no hay F-xxx implementados | `git diff --name-only 8719a66ef8 95fc3e668f -- .claude fork FORK_CHANGES.md`, vacío: el rango no toca rutas del fork |

### Commits de seguridad recibidos

`SECURITY.md` no cambia en el rango (`git diff --stat 8719a66ef8 95fc3e668f -- SECURITY.md`, vacío). Ninguno se descarta. Por clase:

| Clase | Commits | Afecta a DOckerAI |
|---|---|---|
| Aprobaciones atadas al remitente real (steer, redirect, follow-ups, procesos hijo, confirmaciones slash, clarify) | `b77ee87c44`, `b5d8d2ee63`, `74ca38fd65`, `c33bf7cec7`, `59659c24c8`, `39ba2d9967`, `d1aed60ec1`, `b3746e35dd`, `0a5b42e1a0` | Solo en chats compartidos. `approvals.approvers` (por defecto `["*"]`) pasa a cubrir también confirmaciones slash y clarify: conviene fijarlo de forma explícita |
| Autorización en Telegram | `adc5c561df`, `82e0a7b4c1` | No |
| Dashboard: peticiones solo al mismo origen | `8247ac3399`, `e0f07847b8` | Sí, si se expone el dashboard |
| Credenciales: redacción en errores, ámbito de secretos por perfil, `--no-credentials` | `0d046a1c20`, `769746c451`, `0e28218d19`, `cb37fe44b1`, `06a0fd59b0`, `c3586f3f24`, `6f70d08669`, `0c35c98c1a` | Sí |
| Sandbox: el workspace remoto de un subagente SSH no se expande en el host | `773bb452b2`, `213a0c33eb`, `acea369414` | No (solo backend SSH) |
| Imports: el gateway deja de anteponer la raíz del checkout a `sys.path` | `76ec660497` | Sí |
| PM y plugins: instalación perezosa, git fijado, permisos en Windows | `c02af6d14a`, `e60af3c1f0`, `d9102dc190`, `f546a7e88b`, `e1ee6a8103`, `948d6273ee` | Parcial |

No hay commits en `tools/mcp_*`, `tools/environments/docker.py`, `tools/terminal_tool.py` ni `agent/secret_scope*` (`git log --oneline 8719a66ef8..95fc3e668f -- <ruta>`, vacío).

### Impacto en los F-xxx

Ningún F-xxx queda absorbido por el rango. Cambios en los ficheros de enganche de la [sección 4](#42-enganches-por-cambio):

- `tools/delegate_tool.py` (`56a2d7b040`, `0b276a7ac4`): cambia el texto del schema de `delegate_task`; con `delegation.independent_completions`, `group` pasa a ser obligatorio. Afecta a F-003.
- `tools/delegate_tool_child_run.py` (`01a6654bc1`, `c4c693270a`, `325f2c06b0`): un hijo detenido por el watchdog se reporta como `timeout`. `seed_workspace` y `cleanup`, los enganches de F-001, no cambian de contenido (solo de línea: `:825` y `:1138` en la rama).
- `tools/environments/base.py` y `tools/terminal_tool_lifecycle.py` (`c7a14f6acd`, `861f0c5f10`, `f2187d2743`, `b75b0e2857`, `c76545d636`): nuevo contrato de `cleanup()` (`cleanup_stops_processes`). Un backend nuevo de F-001 debe respetarlo.
- Sin cambios: `tools/terminal_tool.py`, `tools/terminal_tool_backends.py`, `tools/terminal_scope.py`, `tools/environments/docker.py`, `toolsets.py`, `model_tools.py`, `tools/mcp_tool*.py` y `docker/`.

### Línea base sobre la rama

Mismo comando que en la [sección 2](#línea-base-suite-completa), sobre `49aaa95a22`:

| Métrica | `development` (`17929cefad`) | `sync/upstream-20261110` (`49aaa95a22`) |
|---|---|---|
| Duración (16 workers) | 3541,5 s | 3247,2 s |
| Ficheros | 7390 | 7460 |
| Tests | 74 108 pasan, 154 fallan, 23 errores, 1027 omitidos | 75 289 pasan, 155 fallan, 25 errores, 1043 omitidos |
| Ficheros con fallo | 89 (3 en importación), 7 inestables | 66 (3 en importación), 9 inestables |

Comparación por fichero (lista de fallos de cada ejecución, `comm` entre ambas):

- 29 ficheros que fallaban en `development` pasan en la rama (14 de `hermes_cli`, 13 de `pm` y 2 de `scripts`): 89 − 29 + 6 = 66.
- 6 ficheros fallan solo en la rama: `tests/ci/test_plugin_catalog_ci_confinement.py`, `tests/hermes_cli/test_plugins_cmd_catalog.py`, `tests/hermes_cli/test_update_parked_branch_guard.py`, `tests/hermes_cli/test_update_post_pull_syntax_guard.py`, `tests/hermes_cli/test_update_zip_two_phase.py` y `tests/scripts/test_release_entrypoint.py`. Cuatro llegaron al tope de tiempo por fichero (300-627 s) con la suite en paralelo. Ejecutados solos sobre la rama pasan los seis: `scripts/run_tests.sh <los 6 ficheros>` → `6 files, 221 tests passed, 0 failed`. No son regresiones del merge.
- Ningún fallo toca delegación, backend Docker de terminal, toolsets ni MCP. Los cuatro de `tests/tools/` son los mismos que en `development`.

### Revisión y entrega

- `verificador` y `revisor-seguridad`: 0 bloqueantes sobre `49aaa95a22` (`mth review status` en la rama).
- La rama lleva la cabecera de `FORK_CHANGES.md` actualizada y el fragmento `fork/changes/sync-upstream-20261110.md`.
- El resumen del PR (aplicados, adaptados, descartados, commits de seguridad, impacto y rutas nuevas) se entrega a Gorka para `mth integrate --summary-file`; al integrar queda en el PR. Los commits de seguridad y el impacto de este informe salen de él.
- El tag `upstream-sync-20261110` se crea al integrar ([procedimiento 01](procedure/01-sincronizacion-upstream.md)).

## 4. Localización en el código (paso 2)

Todas las referencias son `ruta:línea` del commit base. Las que aparecen como `ruta` sin línea se refieren al fichero entero.

### 4.1 Respuestas al paso 2

#### a) Implementación de `delegate_task`

| Elemento | Ubicación |
|---|---|
| Registro de la tool (`toolset="delegation"`) | `tools/delegate_tool.py:934` |
| Función de entrada `delegate_task()` | `tools/delegate_tool.py:566` |
| Construcción del hijo (`AIAgent(..., platform="subagent")`) | `tools/delegate_tool.py:203` (`_build_child_agent`), `:299-306` |
| Construcción de todos los hijos en el hilo principal | `tools/delegate_tool.py:464` (`_build_children`) |
| Un pool por lote (`DaemonThreadPoolExecutor(max_workers=batch.max_children)`) | `tools/delegate_tool_dispatch.py:165` |
| Ejecución de un hijo | `tools/delegate_tool.py:377` (`_run_single_child`), estado en `tools/delegate_tool_child_run.py:777` (`_ChildRun`) |
| Limpieza de un hijo (`finally`) | `tools/delegate_tool.py:439-440` → `tools/delegate_tool_child_run.py:1128` (`_ChildRun.cleanup`) |
| Hijo que nunca llegó a arrancar | `tools/delegate_tool_dispatch.py:123` (`_release_unstarted_child`): no pasa por `seed_workspace` |
| Schema | `tools/delegate_tool.py:792` (`DELEGATE_TASK_SCHEMA`), reescrito en `:759` (ver e) |

#### b) Entorno de ejecución del subagente y herencia del contenedor del padre

| Paso | Ubicación |
|---|---|
| El hijo recibe `task_id` propio (`subagent_id` o `subagent-<n>-<uuid>`) y se llama a `seed_workspace()` dentro de `_run_single_child` | `tools/delegate_tool_child_run.py:820-824`; llamada en `tools/delegate_tool.py:412` |
| Copia el cwd del padre y registra el alias hijo → padre | `tools/delegate_tool_child_run.py:833-837` → `tools/terminal_tool.py:373` (`register_container_alias`) |
| La clave del contenedor se resuelve en `_resolve_container_task_id`. El alias solo se sigue con aislamiento por sesión (Docker y `container_persistent: false`) | `tools/terminal_tool.py:517`, `:543-544`; predicado en `:407-431` |
| Con Docker persistente, hijo y padre comparten contenedor por la clave de perfil o `default`, sin alias | `tools/terminal_tool.py:562-565` |
| Terminal, ficheros y `execute_code` resuelven el mismo entorno en `_active_environments` | `tools/terminal_tool.py:1292` (`_acquire_env`); `tools/file_tools.py:269` (`_create_terminal_env_for_file_ops`); `tools/code_execution_tool.py:411-418` |
| Cierre del hijo: `child.close()` → `cleanup_vm(session_id)` sin `force_remove`, no con `child_task_id` | `tools/delegate_tool_child_run.py:113`, `:1128`; `run_agent.py:945-950`; `agent/client_lifecycle.py:136`; `tools/terminal_tool_lifecycle.py:292` |

#### c) `register_task_env_overrides()`

- Definición: `tools/terminal_tool.py:329`. Guarda los overrides en `_task_env_overrides` (`:247`) con clave calificada por perfil. Un override de `cwd` se aplica de inmediato. `clear_task_env_overrides` (`:365`) los borra.
- Qué cuenta como señal de aislamiento: cualquier clave `*_image` o `env_type` (`:393-404`, `_has_isolation_overrides`). Con ella `_resolve_container_task_id` devuelve la clave propia de la tarea (`:540-541`). Un override solo de `cwd` no aísla.
- Qué se puede sobreescribir por tarea: imagen y `cwd` (`_select_image`, `:641`; `resolve_task_overrides`, `:615`).
- El directorio `environments/` (RL y benchmark) no existe en el árbol base: `git ls-tree -d --name-only upstream-base-20261109 environments` no devuelve nada.
- Llamantes en el árbol base (sin contar tests; `git grep -n register_task_env_overrides 8719a66ef8 -- . ':!tests'`):

| Llamante | Qué registra |
|---|---|
| `batch_runner.py:218-228` | Imagen (`docker_image`, `modal_image`, `daytona_image`, `<backend>_image`) y `cwd` |
| `gateway/session_tui_side.py:282-283` (y `clear_task_env_overrides` en `:296-297`) | `cwd` |
| `gateway/session_policy.py:1179-1183` | `cwd`, conservando los overrides vigentes |
| `acp_adapter/session.py:97-98` | `cwd` |
| `tui_gateway/methods_prompt.py:1245-1247` | `cwd` |
| `tui_gateway/session_workdir.py:545` | `cwd` y `cwd_source` (y `host_workspace` con Docker sin montar el cwd, `:538-544`) |

#### d) Backend Docker de terminal

| Aspecto | Comportamiento | Ubicación |
|---|---|---|
| Selección y construcción | `_ENV_BUILDERS` mapea `docker` a `_build_docker_env`; el resto de backends, y los de plugin, por el mismo mapa | `tools/terminal_tool_backends.py:137`, `:269-271` |
| Configuración | Política `TERMINAL_*` por perfil (`_CONTAINER_KEYS`, `_DOCKER_KWARGS`) | `tools/terminal_tool_backends.py:60-77`, `:89` |
| Creación | `docker run -d ... sleep infinity`, nombre `hermes-<uuid8>` | `tools/environments/docker.py:1022-1037`, `:1039-1043` |
| Hardening base | `--cap-drop ALL` más tres `--cap-add`, tmpfs `/tmp` y `/var/tmp`, `no-new-privileges`, límite de PIDs | `tools/environments/docker.py:328-334`, `:403` |
| Etiquetas fijas | `hermes-agent=1`, `hermes-task-id`, `hermes-profile`, etiqueta de egress y de huella del entorno | `tools/environments/docker.py:754-766` |
| `docker_extra_args` | Se añade al final de los argumentos de `docker run` | `tools/environments/docker.py:741-745` |
| Reutilización | Busca por etiquetas (`hermes-agent`, task, profile, egress, huella) y se engancha a un contenedor previo | `tools/environments/docker.py:773-774`, `:928` (`_attach_existing_container`), `:1243` (`_find_reusable_container`) |
| Limpieza | Con `persist_across_processes` (por defecto) y sin `force_remove`, `cleanup()` no para ni borra el contenedor. Con `force_remove=True` o sin persistencia hace `docker stop` y `docker rm -f` | `tools/environments/docker.py:1284-1334` |
| Reclamo por inactividad | Hilo que llama a `_cleanup_inactive_envs`; `stop_idle()` hace `docker stop`, nunca `rm` | `tools/terminal_tool.py:887-895`, `tools/terminal_tool_lifecycle.py:135` (`_cleanup_inactive_envs`); `tools/environments/docker.py:1337` |
| Reaper de huérfanos | Una vez por proceso; solo contenedores `status=exited` con `hermes-agent=1`, del perfil del llamante y con más de `max_age_seconds` | `tools/terminal_tool.py:199-243`; `tools/environments/docker.py:181-226` |
| Sondas sin etiqueta | `docker run --rm` para comprobar límites de cgroup y contenedores desechables de propiedad de ficheros | `tools/environments/docker.py:469`; `tools/environments/docker_ownership.py:179` |
| Montajes | Bind de `~/.hermes/sandboxes/docker/<task>/{home,workspace}` en modo persistente; credenciales y skills en solo lectura | `tools/environments/docker.py:903-915`, `:552` |

#### e) Schema de las tools y filtrado de toolsets

| Paso | Ubicación |
|---|---|
| `get_tool_definitions(enabled_toolsets, disabled_toolsets)` | `model_tools.py:227` |
| Selección: suma de los toolsets habilitados y resta de los deshabilitados al final | `model_tools.py:333` (`_select_tool_names`), `:300` |
| Schemas del registro, filtrados por `check_fn`, con `dynamic_schema_overrides` | `tools/registry.py:922` |
| `delegate_task` registra `dynamic_schema_overrides=_build_dynamic_schema_overrides` | `tools/delegate_tool.py:947` |
| El override fusiona los parámetros por tarea del proveedor de delegación activo | `tools/delegate_tool.py:759-787`; `tools/delegate_tool_routes.py:60`, `:81` (`schema_extension`) |
| Reescritura posterior del texto de `delegate_task` y puente Tool Search | `model_tools.py:414`, `:499`, `:522-563` |
| Filtro por agente y por tool, fijo en código | `toolsets.py:467` (`agent_tool_drops`) |
| El modelo no elige toolsets: no hay propiedad `toolsets` en el schema y `_build_children` pasa `toolsets=None` | `tools/delegate_tool.py:485`; `toolsets` está en `RESERVED_TASK_PARAMETERS` (`agent/delegation_provider.py:45`) |
| Toolsets del hijo: hereda los del padre (`parent_enabled`); con `toolsets` explícitos los interseca con los del padre y `inherit_mcp_toolsets` (por defecto `True`) vuelve a añadir los `mcp-*` del padre | `tools/delegate_tool_toolsets.py:77`, `:98-106`; `hermes_cli/config_defaults.py:1343` |
| Bloqueo en hijos: `delegate_task`, `clarify`, `memory`, `send_message`, `cronjob_manage` | `tools/delegate_tool_toolsets.py:14-21` |
| Rol por profundidad: el hijo es `orchestrator` solo si `child_depth < max_spawn_depth` (por defecto 1), y entonces recupera `delegate_task` | `tools/delegate_tool.py:245`; `tools/delegate_tool_toolsets.py:67-74`; `hermes_cli/config_defaults.py:1365` |
| Proveedor de delegación: `task_parameters`, `route_task`; `model` y `provider` reservados | `agent/delegation_provider.py:93`, `:111`, `:45` |
| Un `enum` declarado por el proveedor se valida en el núcleo; las claves no declaradas se rechazan | `tools/delegate_tool_routes.py:96-99`, `:288-293` |
| `items.required` queda fijo en `["goal"]` | `tools/delegate_tool.py:847` |
| Proveedor por defecto (`kind: backend`) | `plugins/delegation/default/plugin.yaml`; selector `delegation.backend` en `hermes_cli/config_defaults.py:1313` |

#### f) Carga y arranque de servidores MCP

| Aspecto | Ubicación |
|---|---|
| Entrada `discover_mcp_tools()`: lee `mcp_servers` y conecta | `tools/mcp_tool_discovery.py:604`; `tools/mcp_tool_config.py:709` (`_load_mcp_config`) |
| Llamantes de arranque | `hermes_cli/mcp_startup.py:212`; `gateway/run_bootstrap.py:676-679` |
| Arranque de un servidor stdio con el SDK de `mcp` (`StdioServerParameters`, `stdio_client`) | `tools/mcp_tool_transport.py:365-414` |
| Arranque diferido por servidor (`mcp_servers.<n>.lazy`, por defecto `false`) | `tools/mcp_tool_discovery.py:210-216` |
| Punto único de conexión en la primera llamada | `tools/mcp_tool_discovery.py:306` (`_get_connected_server_for_call`) y `:261` |
| Registro desde caché de schemas sin conectar | `tools/mcp_tool_discovery.py:402`; `tools/mcp_schema_cache.py:59` |
| Parada por inactividad (stdio): `idle_timeout_seconds` y `max_lifetime_seconds`, el hijo se recicla y espera una reconexión diferida | `tools/mcp_tool_server_run.py:264-265`; `tools/mcp_tool_health.py:40-46`; `tools/mcp_tool_server_run.py:378-387` |
| Parada: se señala el grupo de procesos (`os.killpg`) del proceso stdio. El código no gestiona contenedores | `tools/mcp_tool_lifecycle.py:159` (`shutdown_mcp_servers`), `:269-310` |
| Filtro por servidor `mcp_servers.<n>.tools.include/exclude` | `tools/mcp_tool_registration.py:247` |
| Nombre de registro `mcp__<servidor>__<tool>` | `tools/mcp_tool_schema.py:159`, `:172` |
| El CLI no para los MCP al salir (lo hace el gateway) | `hermes_cli/cli_shutdown.py:151-156`; `gateway/run_bootstrap.py:515`, `:708` |
| Las tools MCP no están en el sandbox de `execute_code` | `tools/code_execution_tool.py:43` (`SANDBOX_ALLOWED_TOOLS`) |
| La salida de tools `mcp_*` se envuelve como no confiable | `agent/tool_dispatch_helpers.py:485`, `:572` |
| El puente Tool Search recalcula el catálogo con `get_tool_definitions(enabled_toolsets, disabled_toolsets)`, sin `agent_tool_drops` | `model_tools.py:724`, `:742-745` |
| Hook `pre_tool_call` de plugin: puede bloquear una llamada | `hermes_cli/plugins.py:112`, `:1116-1170`; invocado en `model_tools.py:789-809` |

No hay ninguna mención al MCP Gateway de Docker en el código de Python de upstream, en su documentación ni en `plugin-catalog/` salvo dos descripciones de terceros que usan «gateway» con otro sentido (`plugin-catalog/hireko.yaml`, `plugin-catalog/nvidia-broadcast.yaml`) y un comentario sobre procesos del gateway de Hermes (`tools/mcp_tool_lifecycle.py:80`). Comando: `grep -rni "mcp.gateway" --include=*.py --include=*.md --include=*.yaml .`.

#### g) F-010: invocación de Docker, `docker_extra_args` y abstracción de backends

**Cómo invoca upstream a Docker.** Solo por CLI, nunca por SDK.

| Pregunta | Respuesta | Ubicación |
|---|---|---|
| ¿Binario o SDK? | Binario. `find_docker()`: `HERMES_DOCKER_BINARY`, luego `docker`, luego `podman`, luego rutas de macOS | `tools/environments/docker.py:285-304` |
| ¿Se lee `DOCKER_HOST`? | No. El código de ejecución no lo lee ni lo fija (`grep -rn DOCKER_HOST tools/ agent/ hermes_cli/ gateway/`); se hereda del entorno del proceso. La única aparición es el patrón de aprobación que exige consentimiento a un comando del agente que redirige el daemon (`DOCKER_HOST=`, `docker -H`, `--context`; `tools/approval_detection.py:594-599`) | `tools/environments/remote_common.py:71-74` (`{**os.environ, **values}`) |
| ¿Por invocación? | No. Las tres llamadas con `env=` copian `os.environ` | `tools/environments/docker.py:1049`, `:1127`, `:1165` |
| ¿`-H` o `--context`? | No hay | `tools/environments/docker.py` |
| ¿Varios engines? | El concepto no existe: un binario y un entorno por proceso | — |

**`--runtime` y `docker_extra_args`.** `docker_extra_args` (`hermes_cli/config_defaults.py:358`) es global por perfil. Llega al backend por `_DOCKER_KWARGS` (`tools/terminal_tool_backends.py:69-77`), no por tarea. Por tarea solo se sobreescriben imagen y `cwd` (c). La política `TERMINAL_*` es por perfil (`tools/terminal_scope.py:23`, `_terminal_scope_var`). Las etiquetas `hermes-*` son fijas (`tools/environments/docker.py:754-766`). El flag `--read-only` no aparece en `tools/environments/docker.py`. La red es un booleano global (`docker_network`, `hermes_cli/config_defaults.py:357`; `tools/environments/docker.py:814-848`).

**Abstracción de backends frente a `ExecutionBackend`.**

- Clase base `BaseEnvironment` (`tools/environments/base.py:263`): las subclases implementan `_run_bash()` (`:333`) y `cleanup()` (`:340`); la base ofrece `execute()` (`:669`).
- Backends de núcleo: `local`, `docker`, `modal`, `daytona`, `vercel_sandbox`, `ssh` (`tools/terminal_tool_backends.py:52`, `agent/terminal_env_registry.py:26-29`).
- Backends de plugin: `TerminalEnvironmentProvider` (`agent/terminal_env_provider.py:20`, `create_environment` en `:116`), registro con `PluginContext.register_terminal_environment_provider` (`hermes_cli/plugins_context.py:858`), construcción por `_build_plugin_env` (`tools/terminal_tool_backends.py:236`). Existe `plugin-catalog/singularity.yaml`. `sprites` no aparece como backend en el catálogo.

| Operación de `ExecutionBackend` | Equivalente en upstream |
|---|---|
| `exec(sandbox, cmd)` | Sí: `BaseEnvironment.execute()` |
| `destroy(sandbox)` | Parcial: `cleanup(force_remove=True)` (solo `DockerEnvironment`, `tools/environments/docker.py:1284`); `_cleanup_env` comprueba la firma (`tools/terminal_tool_lifecycle.py:46`) |
| `probe(engine)` | Parcial: comprobación del binario y del daemon (`tools/environments/docker.py:502`, `tools/terminal_tool_backends.py:367`); no lista runtimes ni engines |
| `prepare(task)` | No existe |
| `create(task, spec)` | No existe como interfaz: el backend se construye con la política `TERMINAL_*` (`tools/terminal_tool_backends.py:274`), no con una spec por tarea |
| `collect(task)` | No existe |
| `list_managed(engine)` | No existe; el reaper consulta `docker ps` con filtros propios (`tools/environments/docker.py:181-226`) |

Conclusión (provisional hasta el prototipo): la abstracción de upstream cubre `exec` y parte de `destroy`. Un backend futuro puede aportar su sandbox como proveedor de plugin, pero `probe`, `prepare`, `create(spec)`, `collect` y `list_managed` tendrían que ser interfaz del fork.

### 4.2 Enganches por cambio

Las letras remiten a [4.1](#41-respuestas-al-paso-2).

| ID | Puntos de enganche mínimos | Ficheros de upstream que habría que tocar | Qué se reutiliza de upstream |
|---|---|---|---|
| F-001 | Registrar el override de imagen antes de la primera tool (`_ChildRun.seed_workspace`) y destruir el entorno en el `finally` (`_ChildRun.cleanup`) | `tools/delegate_tool_child_run.py`; registro del flag `delegation.container_runner.enabled` en `hermes_cli/config_defaults.py` (bloque `delegation`, `:1312`) o en `hermes_cli/config_runtime_keys.py` (`CORE_RUNTIME_KEYS`, `:31`); con la alternativa A (4.3), también `tools/terminal_tool_backends.py` | `register_task_env_overrides` / `clear_task_env_overrides`; `cleanup_vm(task_id, force_remove=True)` (`tools/terminal_tool_lifecycle.py:292`); `BaseEnvironment.execute`; `_BASE_SECURITY_ARGS` (`tools/environments/docker.py:328`); patrón de `reap_orphan_containers` (`:181`), que filtra por `hermes-agent=1` y `status=exited`: el reaper de F-001 necesita el suyo por etiquetas `dockerai.*` |
| F-002 | Validar contratos al arrancar y abortar. Ningún punto común que un plugin pueda abortar: los errores de carga se capturan (`hermes_cli/plugins_loader.py:631-639`) y `_load_tools` registra un aviso (`agent/agent_init.py:1005`). Candidatos en núcleo: `main()` y el arranque del gateway | `hermes_cli/main.py` (`main()`, `:3336`); `gateway/run_startup.py:1095` si se cubre el gateway (patrón de `_own_policy_open_startup_violation`, `gateway/run.py:2230`) | Patrón de aviso de `validate_config_structure` / `print_config_warnings` (`hermes_cli/config.py:1052`, `:1097`); `hermes doctor` |
| F-003 | Plugin proveedor de delegación propio (`plugins/delegation/<nombre>/`, `kind: backend`) que declara `subagent` (enum) y `acceptance` en `task_parameters`; llevar el tipo de subagente hasta el hijo | `tools/delegate_tool.py` (`_build_children`, `:464`); `_build_dynamic_schema_overrides` (`:759`) solo si `acceptance` debe ser obligatorio en el schema | Mecanismo de proveedor (`agent/delegation_provider.py:93`, `:111`), validación del `enum` en el núcleo (`tools/delegate_tool_routes.py:96-99`), descripción por proveedor (`schema_extension`, `:81`) |
| F-004 | Pasar al hijo los toolsets del contrato; allowlist por agente y por tool MCP; refuerzo en tiempo de llamada con un hook `pre_tool_call` de plugin, que cubre también el puente Tool Search | `tools/delegate_tool.py` (`_build_children`, `:485`); `toolsets.py` (`agent_tool_drops`, `:467`); `delegation.inherit_mcp_toolsets` debe quedar en `false` o tocarse `tools/delegate_tool_toolsets.py:98-106` | Intersección con los toolsets del padre (`tools/delegate_tool_toolsets.py:77`); filtro `tools.include/exclude` por servidor (`tools/mcp_tool_registration.py:247`); contrato de bloqueo de `pre_tool_call` (`hermes_cli/plugins.py:1116-1170`); salida MCP ya tratada como no confiable (f) |
| F-005 | Lanzar el MCP con un lanzador propio como `command:` (`docker run --rm -i --label ...`) y limpiar por etiqueta con el reaper de F-001; parada explícita al detenerse el agente solo si se exige | Ninguno si se usa el lanzador propio; `tools/mcp_tool_lifecycle.py` solo si se exige parada explícita | `lazy: true` (`tools/mcp_tool_discovery.py:210`), `_get_connected_server_for_call` (`:306`), caché de schemas (`tools/mcp_schema_cache.py`), `idle_timeout_seconds` (`tools/mcp_tool_health.py:40`) |
| F-006 | Preparar `/input` y `/output` en el enganche de creación de F-001; adjuntar el manifiesto al resultado del hijo | `tools/delegate_tool.py` (una línea en `_run_single_child`, junto a `run.account_background_processes(entry)`, `:427`) o `tools/delegate_tool_child_run.py` (`_build_result_entry`, `:622`) | `docker_volumes` pasa los volúmenes con `-v` (`tools/environments/docker.py:872`); `docker_extra_args` es el único camino a `--mount` con `volume-subpath` |
| F-007 | Pedir el permiso dentro del enganche de creación de F-001 | Ninguno adicional | Ninguno: hoy no hay control global (cada lote crea su pool, `tools/delegate_tool_dispatch.py:165`; un lote mayor que `delegation.max_concurrent_children` se rechaza, `tools/delegate_tool_tasks.py:81-86`; el segundo plano rechaza a capacidad y cae a síncrono, `tools/async_delegation.py:960-961`, `tools/delegate_tool_dispatch.py:497-505`) |
| F-008 | El proveedor de F-003 devuelve `model` / `provider` en `route_task` | Ninguno | `ROUTE_KEYS` (`agent/delegation_provider.py:51`), `delegation.model` y `delegation.provider` (`hermes_cli/config_defaults.py:1315-1316`) |
| F-009 | Dockerfile propio que reutilice `docker/` sin editar el de upstream | Ninguno | `docker/` (s6-overlay, `docker/main-wrapper.sh:31`, `docker/stage2-hook.sh`); `Dockerfile:121-163` (s6-overlay) como referencia. Obstáculo: `docker/build_agent.py:21` pasa `ui-tui` y `hermes_cli/web_dist` como `frontends` y `scripts/build/inputs.py:86-92`, `:117-122` exige que existan |
| F-010 | Resolver engine y runtime del contrato y construirlos por tarea (con la alternativa B, módulo propio; con la A, política `TERMINAL_*` por hijo) | Ninguno con la alternativa B; con la A, `tools/terminal_tool_backends.py` y los internos de `tools/environments/docker.py` | `BaseEnvironment` (`tools/environments/base.py:263`), proveedores de plugin (`agent/terminal_env_provider.py`, `agent/terminal_env_registry.py`); ver la tabla de g) |

Hallazgos que cambian el alcance:

- **F-005 y F-008 ya están cubiertos en buena parte por upstream.** F-005: arranque en la primera llamada (`lazy`) y parada por inactividad en stdio. Faltan etiquetas `dockerai.*`, borrado del contenedor (el código solo mata el grupo de procesos), propiedad por agente, parada al detenerse el agente (el CLI no para los MCP), arranque en frío sin caché y allowlist de imágenes MCP. F-008: modelo por tarea mediante el proveedor de delegación y modelo global para hijos.
- **El modelo ya no elige toolsets** (no hay propiedad `toolsets` en el schema; `toolsets=None` en `_build_children`) y **los hijos hoja ya no reciben `delegate_task`** (`DELEGATE_BLOCKED_TOOLS`; con `max_spawn_depth` en 1 todo hijo es hoja). Dos requisitos de F-003 ya se cumplen por defecto; la jerarquía de dos niveles se garantiza manteniendo `max_spawn_depth` en 1.
- **El schema de `delegate_task` no admite campos obligatorios de proveedor:** `items.required` es `["goal"]` (`tools/delegate_tool.py:847`). `acceptance` obligatorio se valida en `route_task` (error en tiempo de llamada) o exige un cambio pequeño en `_build_dynamic_schema_overrides`.
- **El backend Docker existente no admite por tarea red, etiquetas, runtime ni `DOCKER_HOST`.** Solo imagen y `cwd`. Esos valores salen de la política `TERMINAL_*` por perfil, y las etiquetas `hermes-*` están fijas.
- **Los bind mounts del backend apuntan a rutas del host** (`~/.hermes/sandboxes/...`, credenciales y skills): con el daemon accedido desde un contenedor se resuelven en el host. No hay traducción de rutas ni soporte de proxy del socket (F-001 y F-006).
- **Hoy el cierre del hijo no destruye su entorno:** llama a `cleanup_vm(session_id)` sin `force_remove`, y `DockerEnvironment.cleanup()` deja el contenedor vivo con `persist_across_processes` (por defecto). F-001 necesita su propia destrucción en el `finally`.
- **`hermes_cli/config_defaults.py` tiene 3111 líneas**, por encima del tope de 2000 del ratchet de código (`scripts/code_health/config.py:26`): una unidad que ya lo supera conserva su valor actual como tope y solo puede bajar (`:20-21`). Añadir el flag de F-001 allí exige compensar las líneas; la alternativa es `CORE_RUNTIME_KEYS` en `hermes_cli/config_runtime_keys.py`.
- **Nuevo paquete `tools/container_runner/`:** lo cubre `[tool.setuptools.packages.find]` con `tools.*` (`pyproject.toml:707-733`).

### 4.3 Decisión estructural abierta

Cómo crear el sandbox por tarea. Se resuelve en la [sección 7](#7-resultado-propuesto-y-decisión) tras el prototipo; aquí no se decide.

- **A. Reutilizar `DockerEnvironment` de upstream tal cual.** Override de imagen más política `TERMINAL_*` por hijo (ContextVar) para red, extra args y volúmenes. Menos código propio. Queda acoplado a los internos del backend (etiquetas fijas, sondas `docker run --rm` sin etiquetar, montajes bind de credenciales y skills, nombre `hermes-<uuid>`) y sin `DOCKER_HOST` por invocación.
- **B. Módulo propio (`tools/container_runner/`).** Clase de sandbox derivada de `BaseEnvironment`, registrada en `_active_environments` o expuesta como proveedor de backend (`agent/terminal_env_provider.py`). Control total de `docker run` (etiquetas `dockerai.*`, red, runtime, `DOCKER_HOST` por invocación, `volume-subpath`). Mismos dos enganches en delegación.

## 5. Prototipo mínimo (paso 3)

Rama `feat/validation-prototype` (HEAD ``d1f26008eb``), subida, revisada y **sin integrar**: la integración del prototipo es decisión de Gorka. Alternativa A de la [sección 4.3](#43-decisión-estructural-abierta): reutiliza `DockerEnvironment` de upstream con un override de imagen y una política `TERMINAL_*` propia por hijo.

### Qué hace

Con `delegation.container_runner.enabled: true` y `delegation.container_runner.image: <nombre>@sha256:<64 hex>`, cada hijo de `delegate_task`:

1. en `_ChildRun.seed_workspace`, después de sembrar el cwd y el alias, registra el override de imagen (con él, `_resolve_container_task_id` le da clave propia, `tools/terminal_tool.py:540-541`), instala una política `TERMINAL_*` propia (ContextVar `tools/terminal_scope.py:23`, `set_terminal_scope` en `:47`) y crea el contenedor;
2. ejecuta sus tools de terminal con `docker exec` a través del backend de upstream;
3. en `_ChildRun.cleanup`, envenena su política, destruye el contenedor (`cleanup_vm(clave, force_remove=True)` y barrido por la etiqueta `dockerai.sandbox-id`), borra los overrides y restaura la política del padre. Lo hace en éxito, error, timeout e interrupción.

Cambios en upstream: dos enganches de dos líneas en `tools/delegate_tool_child_run.py` y una entrada en `CORE_RUNTIME_KEYS` de `hermes_cli/config_runtime_keys.py` (`git diff --stat origin/development...feat/validation-prototype -- . ':!tools/container_runner' ':!tests' ':!fork' ':!FORK_CHANGES.md'`). El resto vive en `tools/container_runner/` y en dos ficheros de test. **No se toca el bucle de delegación** (`delegate_task`, `_run_single_child`, `tools/delegate_tool_dispatch.py`, `await_child`) ni los internos de `tools/environments/docker.py` y `tools/terminal_tool*.py`.

### Fallo cerrado

La tarea devuelve error y no se crea nada, sin caer al contenedor del padre ni al backend local, cuando: la imagen no va por digest o no está en local (nunca hace `pull`); la política del padre es de rechazo; el hijo va enrutado a otro perfil (`child_profile_scope` llama a `delegated_profile_scope`, que instala la política de ese perfil: `tools/delegate_tool_routes.py:145`, `:149`); hay `worktree_isolation`, ficheros de credenciales registrados, variables de passthrough registradas o `proxy.enabled`. Tras crear el contenedor se inspecciona el real y se exige: `CapDrop` con `ALL`, `CapAdd` dentro de lo que añade upstream, no privilegiado, `no-new-privileges`, límite de PIDs, red `none`, rootfs de solo lectura, `--init`, la imagen por digest, sin namespaces del host ni dispositivos, solo binds de solo lectura de skills y cachés bajo `HERMES_HOME` y ninguna variable inyectada.

### Evidencia

| Comprobación | Resultado | Evidencia |
|---|---|---|
| Flag apagado idéntico a upstream | Los enganches no registran overrides, no instalan política ni llaman a Docker | `tests/tools/test_container_runner.py::test_flag_off_hooks_are_inert_and_flow_matches_upstream` |
| Contenedor propio con otra imagen por digest, endurecido | `docker inspect`: `NetworkMode=none`, `ReadonlyRootfs=true`, `Init=true`, `CapDrop=[ALL]`, `Privileged=false`, etiquetas `dockerai.*` | `tests/integration/test_container_runner_docker.py::test_container_exists_during_task_is_hardened_and_is_removed_after` |
| Eliminación en éxito, error, interrupción y timeout | El contenedor deja de existir (`docker rm`, no solo parado) por el camino real de `_run_single_child` | `::test_child_container_is_removed_on_success_error_and_cancellation`, `::test_timeout_removes_container_and_late_worker_cannot_recreate_or_reach_the_host` |
| Sin secretos | `OPENAI_API_KEY` del proceso (reenviada a propósito por la política del padre) y una variable de passthrough registrada tras crear el sandbox no llegan al contenedor | `::test_container_exists_during_task_is_hardened_and_is_removed_after`, `::test_env_passthrough_registered_after_prepare_never_reaches_the_sandbox` |
| Dos tareas, dos contenedores; ids con prefijo común | Independientes | `::test_two_tasks_get_two_containers`, `::test_long_shared_prefix_task_ids_are_independent` |
| `docker exec`, volumen con nombre y `volume-subpath`, `--read-only`, `--network none` con `runc` | `/input` solo lectura, `/output` escritura, sin ver otras tareas; rootfs de solo lectura; solo `lo`; `--runtime` comprobado en `docker inspect` | `::test_runtime_probe_exec_volume_subpath_readonly_and_no_network[runc]` |
| `runsc` y Kata | Sin probar: no registrados en el daemon | [sección 8](#8-pendientes-y-acciones-denegadas) |

Comandos (con el home de desarrollo aislado): `scripts/run_tests.sh --include-integration tests/tools/test_container_runner.py tests/integration/test_container_runner_docker.py -m "integration or not integration"` → 90 pasan, 0 fallan, 2 omitidos (`runsc` y `kata`, no registrados); tests de upstream de delegación y Docker (`test_delegate.py`, `test_delegate_timeout_cleanup.py`, `test_docker_environment.py`, `test_docker_session_isolation.py`, `test_ensure_task_env.py`, `test_config_runtime_keys.py`) → 212 pasan. Tras cada ejecución, `docker ps -a --filter label=dockerai.managed=1` y `docker volume ls --filter label=dockerai.managed=1` vacíos.

### Revisión

Cinco revisores sobre el HEAD final, 0 bloqueantes (`mth review status` en la rama). Hicieron falta seis rondas. Todos los bloqueantes y los importantes de seguridad vinieron de `revisor-seguridad` y se corrigieron en la rama:

- Bloqueantes: ficheros de credenciales montados por el backend, `snap_compat` heredado (quita `--init` y `no-new-privileges`), límites de cgroup omitidos en silencio si falla la sonda, y variables de passthrough inyectadas en cada `docker exec`.
- Importantes: comprobar `Privileged`, `CapAdd`, namespaces y dispositivos; montajes y entorno por allowlist; perfiles `unconfined` y `sysctls`; binds comparados por par exacto origen-destino.

Los cuatro bloqueantes vienen de comportamientos de `DockerEnvironment` que ninguna clave `TERMINAL_*` desactiva. La rama queda subida y sin integrar.

### Límites de la alternativa A (modos de fallo descubiertos)

| Límite | Efecto | Evidencia | Con la alternativa B |
|---|---|---|---|
| Sonda de cgroup sin etiquetar | El primer hijo de cada proceso lanza un `docker run --rm <imagen> sleep 0` sin `dockerai.*` | `tools/environments/docker.py:452-495`, llamada en `:817` | No existe |
| Binds del host no configurables | Skills y cachés de `~/.hermes` se montan siempre en solo lectura (y se crean en el host); con credenciales registradas, también los ficheros | `tools/environments/docker.py:552-576`, `:713` | Montajes solo desde el contrato |
| Passthrough de entorno en cada `exec` | Hay que sustituir un método interno en la instancia del entorno | `tools/environments/docker.py:650`, `:1087-1124`; `tools/env_passthrough.py:32` (set global de proceso) | `exec` propio sin passthrough |
| Reclamo por inactividad global | Tras `lifetime_seconds` (300 s) sin actividad el contenedor se borra y la siguiente orden crea otro sin el estado anterior | `tools/terminal_tool_lifecycle.py:134-176`; lee el entorno del proceso, no la política del hijo | Ciclo de vida propio |
| Ventana residual en timeout | Un worker que ya pasó la lectura de política antes del envenenamiento podría crear un contenedor tras `release` (no reproducido; lo acota el reclamo por inactividad) | `tools/terminal_tool.py:1292-1320` (`_acquire_env`) | Registro propio |
| Etiquetas y nombre fijos | `hermes-agent=1` y `hermes-<uuid8>` siempre; las `dockerai.*` solo por `docker_extra_args` | `tools/environments/docker.py:754-766` | Etiquetas y nombre propios |
| Sin `DOCKER_HOST` ni `--runtime` por tarea | El engine es el del proceso (hereda `DOCKER_HOST` y `DOCKER_CONTEXT`); `--runtime` solo por `docker_extra_args` | Sección 4.1 g) | Por invocación |
| Verificación después de crear | El contenedor existe y ejecuta el init de sesión de upstream antes de verificarse; si falla la verificación se elimina | `tools/container_runner/lifecycle.py` (`prepare`) | Se valida el `docker run` antes de crearlo |
| Hijos enrutados a otro perfil, `worktree_isolation`, `proxy.enabled` | Rechazados: la política del hijo se sustituiría | `tools/delegate_tool_routes.py:145` | Igual de rechazables, o soportados con política propia |
| Acoplamiento a internos privados | `_creation_locks`, `_resolve_container_task_id`, `_resolve_passthrough_env` en la instancia | `tools/container_runner/lifecycle.py` | Solo `BaseEnvironment` y los dos enganches |

Sin verificar: hijos con un `AIAgent` real (los tests usan agentes dobles por el camino real de `_run_single_child`); delegación paralela y en segundo plano (el paso del ContextVar se dedujo leyendo `tools/delegate_tool_dispatch.py:176` y `tools/async_delegation.py`); usuario no root (el sandbox corre como el usuario de la imagen, con capacidades reducidas).

## 6. Tamaño real del cambio (paso 4)

### Actividad de upstream

Upstream integra unos 1300 commits sin merges al día (`git rev-list --no-merges --count 8719a66ef8..95fc3e668f` → 1300 en ~26 h) y 13 288 commits en 30 días (`git rev-list --count --since=2026-10-11 95fc3e668f`). Commits que tocan cada fichero de enganche (`git rev-list --count --since=<fecha> 95fc3e668f -- <fichero>`):

| Fichero | 7 días | 30 días | 90 días | Líneas | Riesgo |
|---|---|---|---|---|---|
| `tools/delegate_tool_child_run.py` | 4 | 15 | 62 | 1183 | alto |
| `tools/delegate_tool.py` | 5 | 20 | 123 | 956 | alto |
| `toolsets.py` | 1 | 14 | 73 | 507 | medio |
| `tools/delegate_tool_toolsets.py` | 0 | 1 | 14 | 123 | bajo |
| `hermes_cli/config_runtime_keys.py` | 0 | 8 | 8 | 119 | bajo |
| `hermes_cli/config_defaults.py` | 20 | 73 | 471 | 3108 | alto (y por encima del tope de líneas) |
| `hermes_cli/main.py` | 8 | 52 | 428 | 3451 | alto |
| `gateway/run.py` / `gateway/run_startup.py` | 17 / 10 | 61 / 34 | 611 / 164 | 5193 / 2000 | alto |
| `tools/mcp_tool_lifecycle.py` | 0 | 5 | 41 | 432 | bajo |
| `tools/terminal_tool_backends.py` | 0 | 5 | 25 | 403 | bajo |
| `tools/environments/docker.py` | 0 | 8 | 49 | 1394 | medio |

El riesgo depende más del punto exacto que del fichero: los enganches de F-001 son líneas sueltas al final de bloques estables (`seed_workspace` y `cleanup` no cambiaron de contenido en el rango de la sincronización, sección 3).

### Por cambio

| ID | Ficheros de upstream | Líneas estimadas en upstream | Código propio | Riesgo | Notas |
|---|---|---|---|---|---|
| F-001 | `tools/delegate_tool_child_run.py`, `hermes_cli/config_runtime_keys.py` | 5 (medido en el prototipo) | Paquete `tools/container_runner/` | alto en un fichero, por actividad; conflictos de 2 líneas | Con la alternativa B, mismos enganches |
| F-002 | `hermes_cli/main.py`; `gateway/run_startup.py` si se cubre el gateway | 2-6 | Módulo de contratos | alto, por actividad | Ningún plugin puede abortar el arranque |
| F-003 | `tools/delegate_tool.py` (`_build_children`) | 1-5 | Plugin proveedor de delegación | alto, por actividad | `acceptance` obligatorio: en `route_task` (0 líneas) o en el schema (+3) |
| F-004 | `tools/delegate_tool.py`, `toolsets.py` | 5-15 | Hook `pre_tool_call` en plugin | alto / medio | `delegation.inherit_mcp_toolsets: false` por configuración |
| F-005 | Ninguno previsto | 0 | Lanzador de MCP en contenedor | — | Upstream ya tiene `lazy` e `idle_timeout_seconds` |
| F-006 | `tools/delegate_tool_child_run.py` | 0-2 | Dentro de `tools/container_runner/` | alto | Depende de F-001 |
| F-007 | Ninguno | 0 | Proveedor de capacidad | — | Se pide en el enganche de creación de F-001 |
| F-008 | Ninguno | 0 | — | — | Absorbible por el proveedor de F-003 (`route_task`) |
| F-009 | Ninguno | 0 | Dockerfile propio | — | Obstáculo: `docker/build_agent.py:21` exige frontends |
| F-010 | Ninguno con B; con A, internos de `tools/environments/docker.py` | 0 con B | Interfaz `ExecutionBackend` y backend Docker propio | — con B | Con A habría que tocar internos de upstream |

Total estimado: unas 15-35 líneas en 5-7 ficheros de upstream, todas detrás de flags y en puntos de enganche. El resto es código propio del fork.

## 7. Resultado propuesto y decisión

**La decisión es de Gorka.** Propuesta, con la tabla de resultados del [procedimiento 07](procedure/07-validacion-inicial.md#resultados-posibles):

| Resultado posible | ¿Se da? | Evidencia |
|---|---|---|
| El cambio es localizado | **Sí, en la delegación.** Un contenedor por tarea se consigue con dos enganches de dos líneas en `_ChildRun`, sin tocar el bucle de delegación | Sección 5; `git diff origin/development...feat/validation-prototype -- tools/delegate_tool_child_run.py` |
| Exige tocar el bucle de delegación | No | Ídem |
| No es viable sobre el backend existente | **Parcialmente.** Funciona, pero solo con fallo cerrado ante configuraciones habituales y con acoplamiento a internos de `DockerEnvironment` (tabla de límites de la sección 5) | Sección 5, límites de la alternativa A |
| Un runtime alternativo no soporta `docker exec` o los montajes | Sin determinar: `runsc` y Kata no están disponibles en esta máquina | Sección 8 |

**Propuesta:** continuar con F-001 a F-008 según la hoja de ruta. La suposición se confirma en lo que se juega: la delegación no se reescribe. Pero el sandbox se construye como módulo propio (alternativa B) en lugar de sobre `DockerEnvironment`.

### Decisión estructural: cómo se crea el sandbox

| | A. Reutilizar `DockerEnvironment` | B. Módulo propio sobre `BaseEnvironment` |
|---|---|---|
| Enganches en upstream | Los dos de `_ChildRun` | Los mismos dos |
| Código propio | Menor: política e inspección | Mayor: `docker run`, `docker exec`, ciclo de vida; reutiliza `BaseEnvironment` (`tools/environments/base.py:263`) para `execute()` y el snapshot de shell |
| Control de montajes, entorno, etiquetas, nombre, usuario | Indirecto, con rechazos y verificación posterior | Directo, desde el contrato |
| `DOCKER_HOST` y `--runtime` por tarea (F-010) | No | Sí |
| Acoplamiento a internos | `_creation_locks`, `_resolve_passthrough_env`, sonda de cgroup, binds de skills, reclamo por inactividad | Solo `BaseEnvironment` y su contrato de `cleanup()` (`cleanup_stops_processes` tras la sincronización) |
| Riesgo de sincronización | Cambios en `tools/environments/docker.py` (49 commits en 90 días) pueden romper el aislamiento en silencio; la inspección posterior lo detectaría y fallaría cerrado | Cambios en `BaseEnvironment` (67 commits en 90 días) afectan a la interfaz, no al aislamiento |

Recomendación: **B**. Es un ADR para DOckerAI (los ADR del fork viven allí). Propuesta, sin escribir en ese repositorio:

> **ADR-00xx · El sandbox por tarea es un backend propio del fork.** Contexto: la validación inicial (este informe) muestra que reutilizar `DockerEnvironment` exige rechazar credenciales, passthrough, proxy y perfiles enrutados y verificar el contenedor después de crearlo, porque el backend añade montajes, variables y sondas que la configuración no controla. Decisión: el runner de F-001 crea y ejecuta el sandbox con un backend propio derivado de `BaseEnvironment`, y la delegación lo usa mediante los dos enganches de `_ChildRun`. Consecuencias: más código propio; control directo de montajes, entorno, etiquetas, runtime y engine; base de `ExecutionBackend` para F-010; la verificación posterior del prototipo se conserva como defensa en profundidad.

### Correcciones de las specs

Aplicadas en [02 · Cambios sobre upstream](02-cambios-sobre-upstream.md), con su motivo:

| Spec | Corrección | Motivo |
|---|---|---|
| F-001 | El runner verifica el contenedor real tras crearlo y falla cerrado; ninguna variable con secretos tampoco en cada `docker exec`; ningún montaje que no venga del contrato | Modos de fallo descubiertos: el backend de upstream monta ficheros de credenciales, inyecta passthrough en cada `exec` y omite límites en silencio (sección 5) |
| F-001 | Etiqueta `dockerai.sandbox-id` | Dos IDs de tarea pueden coincidir una vez saneados y truncados como etiqueta (63 caracteres), y la limpieza borraría el contenedor de otra tarea |
| F-001 | Lista de modos de fallo y tabla de criterios verificables, cada uno con su eval de [04](04-medicion-y-ci.md#evals-del-mecanismo) | La spec no tenía criterios verificables; se alinean con los tests del prototipo |
| F-001 | «Diferencia con upstream» precisa cómo se comparte el contenedor | Supuesto incompleto: con Docker persistente el hijo comparte por la clave de perfil, no por el alias (sección 4.1 b) |
| F-002 | Impedir el arranque necesita un enganche en el núcleo | Un plugin no puede abortar el arranque (sección 4.2) |
| F-003 | Dos requisitos ya los cumple upstream; `acceptance` obligatorio se valida al enrutar o con un cambio pequeño en el schema | Sección 4.2 |
| F-004 | Requiere `delegation.inherit_mcp_toolsets: false` | Con el valor por defecto, upstream vuelve a añadir los toolsets MCP del agente |
| F-005 | Alcance reducido a lo que falta | Upstream ya tiene arranque diferido y parada por inactividad |
| F-006 | `volume-subpath` verificado con Engine 29.3.1 y `runc` | Sonda real (sección 5) |
| F-008 | Se limita a leer `model` del contrato desde el proveedor de F-003 | Upstream ya permite modelo por tarea |
| F-009 | Dockerfile propio; obstáculo del script de build | El `Dockerfile` de upstream no admite una imagen slim por configuración |

No se ha encontrado ningún supuesto falso que invalide un F-xxx. Los parcialmente absorbidos por upstream (F-005 y F-008, y parte de F-003) siguen como `propuesto`, con el alcance reducido.

### Acciones para Gorka

1. Integrar `chore/test-command` (toca `.claude/`): fija `commands.test`.
2. Integrar `sync/upstream-20261110` con el resumen de PR preparado y crear el tag `upstream-sync-20261110`. Después, `mth sync` en cada rama abierta.
3. Decidir el resultado de la validación (esta sección) y, si se acepta B, escribir el ADR en DOckerAI.
4. Decidir qué hacer con `feat/validation-prototype`: integrarla como base de F-001 o dejarla como evidencia y reescribir el sandbox con B.

## 8. Pendientes y acciones denegadas

| Pendiente | Motivo | Evidencia |
|---|---|---|
| Repetir el prototipo con gVisor (`runsc`) | El daemon solo tiene registrado `runc`; no se instalan runtimes en esta sesión | `docker info --format '{{range $k,$v := .Runtimes}}{{$k}} {{end}}'` → `io.containerd.runc.v2 runc` (Docker Engine 29.3.1) |
| Repetir el prototipo con Kata | Sin runtime Kata registrado y sin KVM en el host (WSL2) | `ls /dev/kvm` → `No such file or directory` |
| Escaneo de secretos (`gitleaks`) y SAST de reglas (`semgrep`) del prototipo y del rango sincronizado | No instalados en la máquina; no se instalan en esta sesión. `bandit` sí se ejecutó: solo avisos bajos (B404, B603) | `command -v gitleaks semgrep` sin resultado |
| Probar el prototipo con un `AIAgent` real, en delegación paralela y en segundo plano | Los tests usan agentes dobles por el camino real de `_run_single_child`; el paso del ContextVar en paralelo y en segundo plano se dedujo del código | Sección 5 |

## Registro de avance

| Fecha | Fase | Estado | Notas |
|---|---|---|---|
| 2026-11-10 | Arranque | hecho | Documentación del fork, principios y `AGENTS.md` de upstream leídos. `mth status`: rama `development`. `mth doctor`: todo correcto salvo dos avisos esperados (`commands.test` vacío y `ci.required = false`). Rama `chore/validation-findings` creada con `mth branch`. |
| 2026-11-10 | 1 · Entorno y línea base | hecho | Entorno aprovisionado en `~/hermes-dev-data`. Línea base registrada en la sección 2. Rama `chore/test-command` subida sin integrar. |
| 2026-11-11 | 2 · Sincronización | hecho | Rama `sync/upstream-20261110` subida y revisada (0 bloqueantes), sin integrar. Línea base sin regresiones. Detalle en la sección 3. |
| 2026-11-11 | 3 · Localización | hecho | Sección 4 completada. Primer borrador de `fork/upstream-paths.yaml`. Entradas F-001 a F-010 en `FORK_CHANGES.md` en estado propuesto. Integrada en `development` (PR #11). |
| 2026-11-11 | 4 · Prototipo | hecho | Rama `feat/validation-prototype` subida, revisada por los cinco revisores (0 bloqueantes, seis rondas) y sin integrar. Detalle en la sección 5. |
| 2026-11-11 | 5 · Evaluación y specs | hecho | Secciones 6 y 7, correcciones de las specs en el doc 02 y riesgo de conflicto de F-002 a F-010 en `FORK_CHANGES.md`. |
