# ADR-007 · `development` se integra sin PR

- Estado: aceptado
- Fecha: 2026-12-24
- Categoría: producto
- Formato: compacto

## Contexto

- [ADR-003](ADR-003-el-repositorio-es-publico.md) exige PR y el check `gitleaks` en `main` y `development`.
- `mth integrate` (claude-methodology 0.23.0) fusiona en local y empuja el merge a `development`, sin PR: esas dos reglas rechazan el push.

## Decisión

1. `development` NO DEBE exigir PR ni check obligatorio; DEBE seguir sin borrado ni force-push (ruleset `claude-methodology-development`).
2. `main` DEBE conservar lo que fija ADR-003: solo por PR, solo merge commit, sin borrado ni force-push y con el check `gitleaks` (ruleset `claude-methodology`).
3. `secrets.yml` DEBE seguir ejecutándose en cada push a `development`.

## Rechazado

- Integrar por PR a mano: se salta `mth integrate` y sus gates.

## Consecuencias

- **+** `mth integrate` funciona sin pasos manuales.
- **−** GitHub ya no bloquea un secreto antes de que llegue a `development`; lo detecta después del push. Antes del push quedan el escaneo de `mth` y la push protection.
- **riesgo** `mth github` vuelve a escribir los rulesets → revisarlos tras ejecutarlo.

## Impone

- [script] Rulesets `claude-methodology` (`main`) y `claude-methodology-development` (`development`) en GitHub.
