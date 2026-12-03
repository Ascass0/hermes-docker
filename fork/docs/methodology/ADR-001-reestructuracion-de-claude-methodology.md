# ADR-001 · Reestructuración de claude-methodology

- Estado: aceptado
- Fecha: 2026-12-03
- Categoría: methodology
- Formato: compacto

## Contexto

Se revisa la configuración de la metodología con la skill `mth-reconfigure` (preguntas: `instrucciones`, `autonomia`, `forja`, `alcance`, `ramas`, `versiones`, `specs`, `decisiones`, `tests`, `revisores`, `idioma`, `ci`, `secretos`, `modelos`).

## Decisión

Decisiones tomadas en la reestructuración:

| Pregunta | Opción | Efecto | Nota |
|---|---|---|---|
| `instrucciones` | `metodologia` | Opus retira de las instrucciones del repo lo que contradice la metodología | — |
| `autonomia` | `full` | autonomy.level = full | — |
| `forja` | `github` | forge = github | — |
| `alcance` | `completa` | trace.legacy_base vacío: todo el contenido cumple las reglas | — |
| `ramas` | `usar` | branches.development = development | — |
| `versiones` | `continuar` | release.tag_prefix = fork-v | — |
| `specs` | `convertir` | Opus convierte los documentos al formato de la metodología en la rama de adopción | — |
| `decisiones` | `mapear` | paths.adr = fork/docs; ids.ADR = ADR-\d{3}; trace.adr_kind = ADR | — |
| `tests` | `ninguno` | commands.test = (vacío) | — |
| `revisores` | `agentes` | review.agents = verificador, revisor-seguridad, revisor-upstream, revisor-parsimonia, revisor-slop; review.paths: revisor-upstream | — |
| `idioma` | `es` | language.docs = es | — |
| `ci` | `crear` | ci.required = true; Opus crea el workflow en la rama de adopción | — |
| `secretos` | `bloquear` | secrets.mode = block; secrets.hook = on; secrets.ci = on | — |
| `modelos` | `equilibrado` | models.ladder = haiku, sonnet, opus; review = sonnet | — |

Cambios en `.claude/methodology.toml`:

| Clave | Antes | Después |
|---|---|---|
| `ci.required` | `false` | `true` |
| `ids.ADR` | — | `{"pattern": "ADR-\\d{3}", "defined_in": ["fork/docs/**/*.md"]}` |
| `models.reviewers` | `{}` | — |
| `review.agents` | `["revisor-seguridad", "verificador", "revisor-upstream", "revisor-parsimonia", "revisor-slop"]` | `["verificador", "revisor-seguridad", "revisor-upstream", "revisor-parsimonia", "revisor-slop"]` |
| `secrets.ci` | `""` | `"on"` |
| `secrets.hook` | `""` | `"on"` |
| `secrets.mode` | `""` | `"block"` |
| `trace.adr_kind` | `"F"` | `"ADR"` |

Migraciones que se hacen en la rama de la reestructuración:

- `instrucciones: metodologia` — Opus retira de las instrucciones del repo lo que contradice la metodología
- `specs: convertir` — Opus convierte los documentos al formato de la metodología en la rama de adopción
- `ci: crear` — ci.required = true; Opus crea el workflow en la rama de adopción

## Rechazado

Las demás opciones de cada pregunta, descritas en la skill `mth-init` de claude-methodology.

## Consecuencias

- Lo que no se preguntó conserva su valor.
- Cambiar una decisión exige un ADR que sustituya a este.

## Impone

- [script] `mth doctor` y `mth trace` comprueban la configuración reestructurada.
