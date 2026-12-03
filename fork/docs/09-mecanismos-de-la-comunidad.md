# 09 · Mecanismos de la comunidad

La comunidad de Hermes ha creado mecanismos para cubrir carencias en casos de uso concretos. El fork puede integrarlos de forma nativa, con un criterio estricto para no divergir sin control.

## Criterio de entrada

Para cada mecanismo, en este orden:

1. **¿Upstream ya lo ha absorbido o tiene un equivalente?** Si es así, se usa el de upstream.
2. **¿Se puede implementar como plugin, skill o config?** Si es así, va a DOckerAI, no al fork.
3. **¿Exige tocar el core?** Solo entonces va al fork, como un F-xxx detrás de un flag.
4. **¿La licencia es compatible?** Ver [08](08-licencias-y-marcas.md).
5. **¿Aporta valor medible a DOckerAI?** Se define el eval que lo demuestra antes de integrarlo.

## Registro

Cada mecanismo evaluado, se integre o no, se anota en [`fork/COMMUNITY_MECHANISMS.md`](../COMMUNITY_MECHANISMS.md):

```markdown
| Mecanismo | Origen | Licencia | Decisión | Destino | Motivo |
|---|---|---|---|---|---|
| <nombre> | <enlace> | MIT | integrado | fork F-0xx | <...> |
| <nombre> | <enlace> | GPL-3.0 | descartado | — | licencia |
| <nombre> | <enlace> | MIT | integrado | DOckerAI plugin | no requiere core |
```

Procedimiento: [04 · Integrar un mecanismo de la comunidad](procedure/04-integrar-mecanismo-comunidad.md).
