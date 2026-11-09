# Instrucciones para Claude Code: hermes-docker

Fork privado de NousResearch/hermes-agent (MIT) para DOckerAI. Documentación en `fork/docs/`.
Base de upstream: `8719a66ef8e7e2a1bd705d595767874c66fd8a48` (tag `upstream-base-20261109`).

@AGENTS.md

## Alcance

- Cambia solo lo que no pueda resolverse con plugins, skills o config. Lo demás va en el repo DOckerAI.
- Cada cambio del core es un `F-xxx` ([fork/docs/02-cambios-sobre-upstream.md](fork/docs/02-cambios-sobre-upstream.md)), detrás de un flag desactivado por defecto.
- Mínimo diff sobre ficheros de upstream: el código nuevo va en módulos propios.
- No borres código de upstream. La purga es lo último ([fork/docs/07-purga.md](fork/docs/07-purga.md)).
- Principio rector: el LLM decide qué hacer; el código determinista decide cómo se ejecuta.

## Git

- Nunca `reset --hard`, `push --force`, `--mirror` ni `push --tags` sobre este repo. Sube tags de uno en uno y solo si se te pide.
- No empujes a `upstream` (push deshabilitado). Nunca fusiones upstream en `main` sin el procedimiento 01.
- No toques `upstream-main` ni el tag `upstream-base-*`.
- Ramas: `feat/F-xxx-...`, `fix/...`, `docs/...`, `sync/upstream-YYYYMMDD`, `security/<id>`.
- Todo PR con `--repo Ascass0/hermes-docker --base main` explícito. Nunca contra NousResearch.
- Commits pequeños, solo los ficheros previstos. `git status` antes de cada commit.

## Merges

- Puedes mergear PRs de `feat/F-xxx` y `docs/` cuando los tests locales pasen y su resultado esté en el PR.
- **No mergees** PRs `sync/*` ni `security/*`: los revisa y mergea Gorka.
- Squash merge. Borra la rama tras mergear.

## CI

- Las GitHub Actions están **desactivadas a propósito**. No las actives ni cambies sus permisos.
- No edites ni borres `.github/workflows/` salvo petición expresa. Tu token no tiene permiso de Workflows.
- Ejecuta los tests relevantes en local y pega el comando y el resultado en el PR.

## Registro

Todo cambio de core actualiza en el mismo PR:

1. `FORK_CHANGES.md` (entrada del F-xxx, con ficheros tocados y flag).
2. `fork/docs/06-mapa-de-rutas.md` (rutas `modified`).
3. Tests propios del cambio.

## Seguridad

- Ningún secreto en ficheros, commits, logs ni salidas pegadas.
- Nunca montes el socket de Docker en un contenedor. El acceso va por proxy con allowlist.
- No expongas puertos de Hermes a internet.
- Si dudas de si algo es seguro, para y pregunta.

## Si algo no encaja

Detente e indícalo: un cambio que contradiga `fork/docs/` o un ADR de DOckerAI requiere decisión de Gorka.
