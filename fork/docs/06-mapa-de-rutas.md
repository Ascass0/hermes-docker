# 06 · Mapa de rutas

`UPSTREAM_PATHS.md` (o un `upstream-paths.yaml` legible por la CI) clasifica cada ruta de upstream. Es la entrada del filtrado de la [política de upstream](03-politica-upstream.md).

## Clasificación

| Estado | Significado | Tratamiento en la sincronización |
|---|---|---|
| `kept` | Sin modificar | Los cambios de upstream se aplican directamente |
| `modified` | Modificada por un F-xxx | Los cambios de upstream se revisan contra el F-xxx |
| `removed` | Eliminada en la purga | Los commits que solo tocan estas rutas se ignoran |
| `excluded-from-image` | En el repo, fuera de la imagen slim | Se sincroniza; baja prioridad |

## Formato

```yaml
upstream_base: <commit>
paths:
  - path: <ruta o glob>
    status: kept | modified | removed | excluded-from-image
    changes: [F-001]        # solo si status es modified
    reason: <texto breve>
```

## Reglas

- Se rellena durante la [validación inicial](procedure/07-validacion-inicial.md) y se actualiza con cada cambio y cada purga.
- Una ruta nueva de upstream que no aparezca en el mapa se trata como `kept` y se señala en el PR de sincronización para clasificarla.
