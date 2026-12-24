# ADR-003 · El repositorio es público

- Estado: aceptado; la decisión 2 queda sustituida para `development` por [ADR-007](ADR-007-development-sin-pr-obligatorio.md)
- Fecha: 2026-12-05
- Categoría: producto
- Formato: compacto

## Contexto

- En un repo privado del plan gratuito no hay protección de rama ni rulesets: solo `mth integrate` exigía la CI en verde, y un merge manual en GitHub se la saltaba ([ADR-001](../methodology/ADR-001-reestructuracion-de-claude-methodology.md), riesgo).
- Un runner propio no resuelve eso: da minutos y Docker, no protección de rama.
- El historial propio (35 commits de `development` y 1 de `main` sobre `upstream/main`) no tiene secretos; las coincidencias del historial completo son datos de prueba de upstream, ya públicos.
- El código de Hermes es MIT ([08](../08-licencias-y-marcas.md)).

## Decisión

1. El repositorio DEBE ser público para poder exigir la CI y la protección de rama en GitHub.
2. `main` y `development` DEBEN estar protegidas por el ruleset `claude-methodology`: solo por PR, solo merge commit, sin borrado ni force-push y con el check `gitleaks` obligatorio.
3. DEBEN estar activos el escaneo de secretos con push protection y las alertas de Dependabot.
4. Los workflows de colaboradores externos DEBEN requerir aprobación manual (`all_external_contributors`).
5. NO DEBE usarse un runner propio mientras el repo sea público: un PR externo ejecutaría código en la máquina.
6. Los evals que necesitan Docker, `runsc` o `kata` DEBEN correr en local con un script propio (`commands.test`), no en GitHub.
7. Los workflows de upstream DEBEN seguir desactivados uno a uno ([procedimiento 01](../procedure/01-sincronizacion-upstream.md)).
8. El fork NO DEBE presentarse como oficial y DEBE conservar el aviso MIT ([08](../08-licencias-y-marcas.md)).

## Rechazado

- Plan de pago: coste sin necesidad para un solo desarrollador.
- Seguir privado con gates locales: sin protección de rama, un merge manual salta los gates.
- Runner propio con repo público: riesgo de ejecución de código ajeno.

## Consecuencias

- **+** GitHub impide merges sin PR ni check; no depende de que `mth` se use.
- **+** Sin límite de minutos de Actions.
- **−** Specs, ADR y diseño (incluido F-011 a F-015) son públicos.
- **riesgo** `mth github` vuelve a escribir el ruleset sin el check obligatorio → reañadirlo tras ejecutarlo.
- **riesgo** Cualquiera puede abrir PRs y abrir workflows → aprobación manual de externos y mantener solo el workflow `secrets`.

## Impone

- [script] Ruleset `claude-methodology` en GitHub, con `required_status_checks: gitleaks`.
- [criterio] `revisor-seguridad`: ningún workflow nuevo con `pull_request_target` ni con secretos expuestos a PR externos.
