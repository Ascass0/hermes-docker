# Informe de validación inicial

Entregable del [procedimiento 07](procedure/07-validacion-inicial.md). Cada afirmación lleva su evidencia: comando, ruta y línea. Las rutas son relativas a la raíz del repositorio y las líneas corresponden al commit base salvo que se indique otro.

- **Commit base de upstream:** `8719a66ef8e7e2a1bd705d595767874c66fd8a48` (tag `upstream-base-20261109`; `git rev-parse upstream-base-20261109^{commit}`).
- **Estado:** en curso. La decisión final es de Gorka.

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
- La suite deja cinco directorios sin seguimiento en la raíz del repo (`default/`, `fixture/`, `owned/`, `p/`, `target/`), con la estructura de un `HERMES_HOME` vacío. Se borraron tras la ejecución.

### Comando de test acotado

Propuesto para `commands.test` en la rama `chore/test-command` (pendiente de Gorka, por tocar `.claude/`): 29 ficheros, 577 tests, 26 s de reloj. Cubre delegación (`test_delegate*.py`, `test_delegation_backends.py`), backend Docker de terminal y entornos por tarea (`test_docker_*.py`, `test_ensure_task_env.py`, `test_base_environment.py`, `test_terminal_plugin_image_override.py`, `test_terminal_env_registry.py`), toolsets y registro (`test_toolsets.py`, `test_registry.py`, `test_model_tools.py`) y MCP (`test_mcp_tool.py`, `test_mcp_lazy_start.py`, `test_mcp_schema_cache.py`, `test_mcp_trust_gating.py`). Todos usan dobles de Docker: no crean contenedores.

## 3. Sincronización base con upstream

Pendiente (fase 2).

## 4. Localización en el código (paso 2)

Pendiente (fase 3).

## 5. Prototipo mínimo (paso 3)

Pendiente (fase 4).

## 6. Tamaño real del cambio (paso 4)

Pendiente (fase 5).

## 7. Resultado propuesto y decisión

Pendiente (fase 5). La decisión es de Gorka.

## 8. Pendientes y acciones denegadas

| Pendiente | Motivo | Evidencia |
|---|---|---|
| Repetir el prototipo con gVisor (`runsc`) | El daemon solo tiene registrado `runc`; no se instalan runtimes en esta sesión | `docker info --format '{{range $k,$v := .Runtimes}}{{$k}} {{end}}'` → `io.containerd.runc.v2 runc` (Docker Engine 29.3.1) |
| Repetir el prototipo con Kata | Sin runtime Kata registrado y sin KVM en el host (WSL2) | `ls /dev/kvm` → `No such file or directory` |

## Registro de avance

| Fecha | Fase | Estado | Notas |
|---|---|---|---|
| 2026-11-10 | Arranque | hecho | Documentación del fork, principios y `AGENTS.md` de upstream leídos. `mth status`: rama `development`. `mth doctor`: todo correcto salvo dos avisos esperados (`commands.test` vacío y `ci.required = false`). Rama `chore/validation-findings` creada con `mth branch`. |
| 2026-11-10 | 1 · Entorno y línea base | hecho | Entorno aprovisionado en `~/hermes-dev-data`. Línea base registrada en la sección 2. Rama `chore/test-command` subida sin integrar. |
