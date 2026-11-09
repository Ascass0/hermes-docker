# 05 · Registro de divergencias

`FORK_CHANGES.md`, en la raíz del fork, es la fuente de verdad sobre en qué difiere el fork de upstream.

## Cabecera

```markdown
# FORK_CHANGES

Upstream base: NousResearch/hermes-agent @ <commit o tag>
Última sincronización: YYYY-MM-DD (tag: upstream-sync-YYYYMMDD)
```

## Entrada por cambio

```markdown
## F-001 · Runner de contenedores efímeros por tarea

- Estado: propuesto | en desarrollo | activo | retirado | absorbido por upstream
- Flag: delegation.container_runner.enabled
- Motivación: <por qué no puede hacerse con plugin, skill o config>
- Origen: propio | comunidad (<enlace y licencia>)
- Ficheros de upstream modificados: <rutas>
- Ficheros nuevos: <rutas>
- Tests: <rutas>
- Evals afectados: <IDs>
- Riesgo de conflicto con upstream: bajo | medio | alto
- Notas de sincronización: <conflictos resueltos, decisiones>
```

## Reglas

- Ningún cambio en el core se mergea sin su entrada.
- Si upstream implementa algo equivalente, el cambio pasa a "absorbido por upstream" y se planifica su retirada.
- Los cambios retirados se mantienen en el registro, para conservar el historial.
