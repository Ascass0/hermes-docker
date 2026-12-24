# ADR-002 · El scope de un engagement es una propiedad de la red

- Estado: propuesto
- Fecha: 2026-12-03
- Categoría: producto
- Formato: compacto

## Contexto

- El fork es infraestructura para herramientas de búsqueda de vulnerabilidades ([ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)), incluida la ciberseguridad ofensiva autorizada (pentesting, validación de hallazgos, auditoría). Fuente: [informe ARTEX](../10-uso-mixto-ciberseguridad.md).
- ARTEX (AGPL-3.0) resuelve la coordinación en sesiones largas y la trazabilidad del tráfico, pero guarda el scope en una tabla que extrae el LLM y sus workers comparten entorno: el scope depende del modelo.
- El fork ya aísla (F-001; F-010 previsto); le falta controlar adónde llega la red, qué se aprueba, cómo se para todo y cómo se audita.
- El fork es MIT: no admite código AGPL ([08](../08-licencias-y-marcas.md)).

## Decisión

1. El scope DEBE aplicarse en la red del sandbox (F-011), no en el prompt ni en una herramienta que dependa del modelo.
2. Sin scope vigente, un tipo con red `controlled` NO DEBE estar disponible. NO DEBE degradarse a `none` en silencio ni a red abierta.
3. El scope DEBE ser de escritura humana y con ventana temporal; el modelo NO DEBE poder cambiarlo.
4. La aprobación por tool (F-012) NO DEBE tratarse como frontera de seguridad: es fricción y auditoría. La frontera es F-011 más F-001/F-010.
5. Parar un engagement (F-013) DEBE funcionar sin pasar por el proceso del agente.
6. De ARTEX se reimplementan ideas; NO DEBE copiarse código ([procedimiento 04](../procedure/04-integrar-mecanismo-comunidad.md), paso 2.3).
7. Ningún cambio de la serie F-011 a F-015 se publica sin los evals de aislamiento de red y de engagements.
8. Todo cambio de la serie va detrás de un flag desactivado por defecto; con el flag desactivado el comportamiento es el de F-001.

## Rechazado

- Scope en una tabla extraída por el LLM: sin enforcement; una inyección de prompt lo amplía.
- Un proxy HTTP como único control de red: no ve TCP/UDP en bruto (escaneos, exploits de red).
- Pasarela por engagement: compartir el espacio de red entre tareas rompe el aislamiento de F-001.
- Reutilizar código de ARTEX: AGPL-3.0 obligaría a cambiar la licencia del conjunto.
- Aprobación por patrón como control principal: se evade (`bash -c "$(base64 -d …)"`, binarios renombrados).

## Consecuencias

- **+** Un destino fuera de scope no es alcanzable aunque el modelo esté comprometido.
- **+** Parada de emergencia y evidencia auditable desde la primera tarea.
- **−** Una pasarela más por tarea `controlled`: latencia de arranque y capacidad (F-007).
- **−** Cinco cambios más en el fork, con conflicto medio con upstream en la creación de contenedores.
- **riesgo** Un runtime (`runsc`, `kata`) que filtre tráfico fuera de las reglas → ningún runtime es compatible con `controlled` sin un eval de aislamiento que lo demuestre.
- **riesgo** Uso no autorizado del sistema → sin scope no hay red `controlled`; el scope exige un humano y una ventana.

## Impone

- [criterio] `revisor-seguridad` y `revisor-upstream`: ningún F-011 a F-015 sin flag desactivado por defecto.
- [criterio] `revisor-adr`: las specs F-011 a F-015 no relajan las decisiones 1 a 5.
- [criterio] Publicación de imagen ([procedimiento 06](../procedure/06-publicacion-de-imagen.md)): evals de aislamiento de red y de engagements en verde.
