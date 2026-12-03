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

Migraciones hechas en la rama de la reestructuración:

| Migración | Resultado |
|---|---|
| `instrucciones: metodologia` | Sin cambios: `.claude/CLAUDE.md` ya da precedencia a la metodología en git y procesos; `AGENTS.md` y el `CLAUDE.md` de la raíz son de upstream y NO DEBEN modificarse |
| `specs: convertir` | F-001…F-010 pasan a `fork/docs/specs/F-0NN-*.md` en formato compacto, con `FM-NN` y `AC-NN` (EARS) sacados de su comportamiento y criterios, sin requisitos nuevos; estado `aprobada`. `02-cambios-sobre-upstream.md` queda como índice con el modelo de ejecución |
| `ci: crear` | El workflow es `.github/workflows/secrets.yml` (plantilla del plugin). No se crea otro: sin `commands.test` no tendría nada que ejecutar. En GitHub: Actions activado (solo acciones de GitHub, token de solo lectura) y los 45 workflows de upstream desactivados uno a uno |

Decisiones derivadas:

1. Los ADR del fork usan `ADR-NNN` (`trace.adr_kind = "ADR"`); `F-NNN` queda reservado a los cambios sobre upstream. Motivo: con `adr_kind = "F"`, `mth update` numeró su ADR como el siguiente F-NNN libre.
2. `paths.specs = fork/docs/specs`, `ids.F.defined_in = fork/docs/specs/*.md` y `trace.acceptance = true`.
3. `paths.tests = tests/fork/**`: los tests propios del fork van separados; los de upstream NO DEBEN trazarse (no llevan `verifies:`).
4. Agentes del catálogo: `revisor-fallos`, `revisor-diseno`, `revisor-adr` y `explorador-specs` instalados; `revisor-seguridad` y `revisor-parsimonia` sustituidos por los del catálogo, con el contexto del fork en su sección local. `diagnosticador` queda fuera hasta que exista `commands.test`.
5. Formato compacto: los docs de `fork/docs` que no son specs ni ADR se quedan como están.
6. Se restauran en `.claude/methodology.toml` las claves que la regeneración omitió (`forge`, `autonomy`, `models`, `hooks`, `language`, `plans`, `limits`, `audit`, `secrets.baseline`, `roles.planner`, `trace.legacy_base`), con los valores decididos.

## Rechazado

Las demás opciones de cada pregunta, descritas en la skill `mth-init` de claude-methodology.

## Consecuencias

- Lo que no se preguntó conserva su valor.
- Cambiar una decisión exige un ADR que sustituya a este.
- **−** Cada sincronización debe desactivar en GitHub los workflows nuevos de upstream (procedimiento 01, paso 3.4).
- **riesgo** Sin protección de rama (plan del repositorio), el check de secretos solo lo exige `mth integrate`; un merge manual en GitHub lo saltaría.

## Impone

- [script] `mth doctor` y `mth trace` comprueban la configuración reestructurada.
