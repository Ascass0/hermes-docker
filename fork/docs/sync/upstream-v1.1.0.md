# Sincronización con upstream `v1.1.0`

Base: `8719a66ef8` → `v1.1.0` (`064c0c9df2`). Procedimiento: [01](../procedure/01-sincronizacion-upstream.md).

## Fallos de seguridad que cierra

| Aviso | Gravedad | Zona | Test de upstream |
|---|---|---|---|
| GHSA-jhq9-2fj9-wjvq | alta | rutas de revisión git del dashboard | `tests/hermes_cli/test_web_git_review_refs.py` |
| GHSA-p22p-9ph6-gmrh | alta | entorno de pantalla de Bot Desktop | `tests/bots/desktop/test_bot_desktop_published_env.py` |
| GHSA-rfch-f32v-386j | media | puerta de activación de plugins | `tests/hermes_cli/test_plugin_api_consent_gate.py` |

## Cambios que afectan al fork

- La delegación pasa de `tools/delegate_tool*.py` a `agent/subagents/`.
- Los backends de terminal pasan de `tools/environments/` a `terminal_backends/`.
- F-001 importa ya las rutas nuevas, no los shims de `hermes_agent/compat/`; sus dos enganches están en `agent/subagents/child_run.py`.
- Upstream añade el argumento `device` a las tools: un subagente podía salir de su contenedor hacia el ordenador del usuario o una máquina SSH. F-001 lo rechaza (AC-15).
- Upstream reanuda subagentes (`action='continue'`): con F-001 activo, el hijo reanudado recibe un contenedor nuevo y `/work` empieza vacío.
- Las rutas de delegación admiten instrucciones y tope de toolsets (`2a5a70eda7`): revisar antes de implementar F-002 a F-004.
- Los tests de delegación, Docker y MCP del gate cambian de carpeta.

## Secretos heredados

- `gitleaks` marca 147 coincidencias en los commits de upstream (`.gitleaks-baseline.json`) y 156 en el árbol completo (`.gitleaksignore`).
- Revisadas el 2026-12-24: datos de prueba, ejemplos de documentación, identificadores y la clave de búsqueda pública del buscador de la documentación de upstream. Todas en ficheros de upstream y ya públicas.
- No hay ningún secreto del fork que rotar.

## Descartado

- `sync/upstream-20261110` (`95fc3e668f`): contenida en `v1.1.0`, no cierra ninguno de los tres avisos. No se integra.
