<!-- claude-methodology:start -->
## Metodología

Este repositorio sigue **claude-methodology**. La configuración está en `.claude/methodology.toml`; los principios se cargan al iniciar cada sesión.

- Documentación: `fork/docs/` · Specs: `fork/docs/` · ADRs: `fork/docs/<categoría>/`
- Fragmentos de changelog: `fork/changes/` · Changelog: `fork/CHANGELOG.md`
- Todo el trabajo parte de una spec y pasa por las skills `mth-*`. Nunca se reescribe historia compartida.
<!-- claude-methodology:end -->

## Precedencia frente a las instrucciones de upstream y del fork

`CLAUDE.md` y `AGENTS.md` de la raíz (y los `AGENTS.md` de cada área) no se modifican: pertenecen a upstream o a la documentación previa del fork.

- **Código de Hermes:** sus convenciones aplican tal cual: estructura facade + siblings, límites de complejidad, tests con `scripts/run_tests.sh`, `get_hermes_home()`, ámbito de perfil, frontera core/plugins, dependencias acotadas, flags desactivados por defecto, registro de cada `F-xxx`, y las reglas de seguridad y de CI desactivada.
- **Git, ramas, PRs, commits y proceso:** manda claude-methodology. Ramas con `mth branch`, commits con `mth commit`, integración en `development` con `mth integrate` (merge commit, nunca squash ni rebase) y versiones con `mth release`. Esto sustituye a lo que esos ficheros dicen sobre squash merge, PRs directos contra `main`, rebase antes de mergear y nombres de rama.
- Las restricciones de los ficheros de upstream que no contradicen la metodología se mantienen: no tocar `upstream-main` ni los tags `upstream-base-*`, no empujar a `upstream`, no mergear `sync/*` ni `security/*` sin Gorka, PRs siempre en `Ascass0/hermes-docker`.
- La aprobación de Gorka para integrar `sync/*` y `security/*` la impone el hook `PreToolUse` [`.claude/hooks/require-gorka.py`](hooks/require-gorka.py), registrado en `.claude/settings.json`: ante `mth integrate` o `mth hotfix finish` en una de esas ramas de primer nivel pide confirmación humana, y si el hook falla también la pide.
