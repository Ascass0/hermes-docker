# 09 · Mecanismos de la comunidad

La comunidad de Hermes ha creado mecanismos para cubrir carencias en casos de uso concretos. El fork puede integrarlos de forma nativa, con un criterio estricto para no divergir sin control.

## Criterio de entrada

Para cada mecanismo, en este orden:

1. **¿Upstream ya lo ha absorbido o tiene un equivalente?** Si es así, se usa el de upstream.
2. **¿Es genérico?** Lo concreto de un caso de uso va en el proyecto consumidor.
3. **¿La licencia es compatible?** Ver [08](08-licencias-y-marcas.md).
4. **¿Aporta valor al [objetivo](01-objetivo-y-alcance.md)?** Se define el eval del mecanismo que lo demuestra antes de integrarlo.
5. **¿Se puede implementar fuera del core?** Va en este repo como plugin, skill o configuración; solo si no hay otra vía toca el core, como un F-xxx detrás de un flag.

## Registro

Cada mecanismo evaluado, se integre o no, se anota en [`fork/COMMUNITY_MECHANISMS.md`](../COMMUNITY_MECHANISMS.md):

```markdown
| Mecanismo | Origen | Licencia | Decisión | Destino | Motivo |
|---|---|---|---|---|---|
| <nombre> | <enlace> | MIT | integrado | fork F-0xx | <...> |
| <nombre> | <enlace> | GPL-3.0 | descartado | — | licencia |
| <nombre> | <enlace> | MIT | integrado | fork, plugin | genérico; no requiere core |
| <nombre> | <enlace> | MIT | descartado | proyecto consumidor | concreto de un caso de uso |
```

Procedimiento: [04 · Integrar un mecanismo de la comunidad](procedure/04-integrar-mecanismo-comunidad.md).
