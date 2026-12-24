# ADR-008 · El límite de líneas solo mide código del fork

- Estado: aceptado
- Fecha: 2026-12-24
- Categoría: producto
- Formato: compacto

## Contexto

- `mth` compara el tamaño de cada fichero con `development`: una sincronización cuenta todo el código de upstream como crecimiento propio (673 hallazgos al traer `v1.1.0`).
- El fork no divide ficheros de upstream: hacerlo multiplica los conflictos.

## Decisión

1. `limits.exclude` DEBE listar las rutas de upstream; el límite de 1000 líneas DEBE seguir en lo propio del fork (`tools/container_runner/`, `fork/`, `tests/fork/`, `.claude/`).
2. Los cambios del fork en ficheros de upstream DEBEN seguir siendo mínimos (`revisor-upstream`).
3. `.gitleaks-baseline.json` queda fuera del límite.

## Rechazado

- Una excepción con techo por fichero: unas 200, a regenerar en cada sincronización.
- Subir `max_file_lines`: relaja también el código propio.

## Consecuencias

- **+** Una sincronización no se bloquea por código ajeno.
- **−** Los enganches del fork en ficheros de upstream ya no se miden.
- **riesgo** Una ruta nueva de upstream en la raíz se mide hasta listarla → añadirla en esa sincronización.

## Impone

- [script] `limits.exclude` en `.claude/methodology.toml`, que aplica `mth trace`.
