# 10 · Control para ciberseguridad

La ciberseguridad autorizada (pentesting, validación de hallazgos, auditoría) es el objetivo del fork ([01](01-objetivo-y-alcance.md), [ADR-006](producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)). El fork aísla cada tarea (F-001; F-010 previsto); para uso ofensivo hace falta además **control**: adónde llega la red de un sandbox, qué comandos requieren aprobación, cómo se para todo de inmediato y cómo se audita.

Fuente: informe «hermes-fork: mejoras inspiradas en ARTEX» (2026-11-23). Decisión: [ADR-002](producto/ADR-002-el-scope-de-un-engagement-es-una-propiedad-de-la-red.md). Los mecanismos de control, el formato del registro de auditoría y sus evals son de este repo. El almacén de hechos, la planificación por eventos, los subagentes de seguridad, los evals de calidad y los visores o análisis del registro son de cada proyecto consumidor.

**Principio:** el scope es una propiedad de la red, no del prompt. Si un destino no es alcanzable desde el sandbox, no hay inyección de prompt que lo haga alcanzable.

## Cambios

| ID | Cambio | Prioridad | Origen de la idea en ARTEX |
|---|---|---|---|
| [F-013](specs/F-013-engagements.md) | Engagements: espacio de nombres, pausa y parada de emergencia | P0 | Pausa y drenado del engine |
| [F-015](specs/F-015-registro-de-auditoria.md) | Registro de auditoría por tarea | P0 | Vista de tráfico y trazas |
| [F-011](specs/F-011-red-con-egreso-controlado.md) | Red con egreso controlado: scope en L3/L4 y grabación L7 | P0 | Proxy que graba |
| [F-014](specs/F-014-argumentos-mcp-fijados.md) | Argumentos MCP fijados por el runner (condicional) | P1 | Carencia de ARTEX: scope sin enforcement |
| [F-012](specs/F-012-politica-de-aprobacion.md) | Política de aprobación por tool en el contrato | P1 | Guard de aprobación de tools |

Todos van detrás de un flag desactivado por defecto; con el flag desactivado el comportamiento es el de F-001.

## Qué se toma de ARTEX

| Práctica | Decisión | Motivo |
|---|---|---|
| Proxy que graba el tráfico Bash y HTTP | Adoptar y ampliar (F-011) | Evidencia y auditoría; ampliado a L3/L4 porque un proxy HTTP no ve TCP/UDP en bruto |
| Guard de aprobación de tools | Adoptar (F-012) | Fricción y auditoría sobre acciones destructivas o ruidosas |
| Pausa, timeouts y drenado | Adoptar y ampliar (F-013) | Requisito contractual habitual: parar en minutos |
| Scope en una tabla extraída por el LLM | Descartar | Sin enforcement: depende del modelo |
| Workers que comparten entorno | Descartar | Es el problema de F-001 |
| Código fuente | No reutilizar | AGPL-3.0, incompatible con el fork MIT; solo ideas ([09](09-mecanismos-de-la-comunidad.md), [`COMMUNITY_MECHANISMS.md`](../COMMUNITY_MECHANISMS.md)) |

## Orden de implementación

```
F-001 + F-007 ──▶ F-013 ──▶ F-014 (solo si la validación lo exige)
F-001 + F-006 ──▶ F-015
F-013 + F-015 ──▶ F-011
F-001 + F-015 ──▶ F-012
```

1. F-013: requiere F-001 y F-007; barato, da la parada de emergencia.
2. F-015: sin él, F-011 y F-012 no tienen dónde dejar evidencia.
3. F-011: el de mayor coste y valor. Empezar por la prueba de concepto de `--network container:` en `runc`, `runsc` y `kata`.
4. F-014: solo si Hermes no permite fijar argumentos MCP por configuración.
5. F-012: el último; es el que menos seguridad real aporta.

Criterio de publicación: ningún cambio de la serie se publica sin que pasen los evals de aislamiento de red y de engagements de este repo ([04](04-medicion-y-ci.md)).

## Riesgos globales

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Un runtime filtra tráfico fuera de las reglas de la pasarela | Ataque fuera de scope: incidente legal | Evals de aislamiento por runtime; sin marca `controlled` no hay uso |
| Usar F-012 como frontera de seguridad | Falsa sensación de control | Documentarlo en la spec y el README; la frontera es F-011 |
| Crecimiento del fork y conflictos con upstream | Coste de sincronización | Flags, interfaces (`ScopeProvider`) y la máxima lógica fuera del core |
| Uso no autorizado | Legal y reputacional | Sin scope no hay red `controlled`; el scope exige un humano y una ventana; auditoría encadenada |
| Una pasarela por tarea | Latencia y capacidad | Medir y ajustar `weight` en F-007 |

## Hallazgos de la revisión del informe

Corregidos en las specs; cada uno queda como pregunta abierta en la spec que lo afecta.

| Hallazgo | Dónde |
|---|---|
| F-011 declaraba requerir solo F-013, pero registra `egress.deny` en F-015 y su orden lo pone tras F-015 | F-011 requiere F-013 y F-015 |
| El log de F-015 se ubica en `/artifacts/`, que el contenedor del agente monta en lectura y escritura (F-006), y el runner corre en ese contenedor: «solo lo escribe el runner» no se cumple frente a un agente comprometido | F-015, pregunta abierta 1 |
| La parada de F-013 «sin pasar por el agente» exige que el estado del engagement no sea escribible desde el contenedor del agente | F-013, pregunta abierta 1 |
| Con `--network container:`, la comprobación de F-001 (`NetworkMode=none`) cambia para `controlled` | F-011, AC-12 |
| La pasarela y el sandbox comparten espacio de red: el sandbox ve los puertos locales de la pasarela y el proxy transparente puede redirigirse a sí mismo | F-011, pregunta abierta 6 |
| `NET_RAW` y `NET_ADMIN` salen del `--cap-drop ALL` de F-001 | F-002: `network.capabilities` es clave bloqueada |
