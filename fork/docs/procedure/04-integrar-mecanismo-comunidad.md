# Procedimiento 04 · Integrar un mecanismo de la comunidad

**Cuándo:** se identifica una mejora creada por la comunidad que sirve al [objetivo del fork](../01-objetivo-y-alcance.md).

## Pasos

1. **Registrar** el mecanismo en [`fork/COMMUNITY_MECHANISMS.md`](../../COMMUNITY_MECHANISMS.md): nombre, enlace y licencia.
2. **Aplicar el criterio de entrada** de [09](../09-mecanismos-de-la-comunidad.md):
   1. ¿Ya está en upstream? → usar upstream. Fin.
   2. ¿Concreto de un caso de uso? → va en el proyecto consumidor. Fin.
   3. ¿Licencia incompatible? → descartar o reimplementar desde cero sin copiar código. Documentar.
3. **Definir el eval** del mecanismo que demuestra su valor.
4. **Integrar** siguiendo el [procedimiento 03](03-anadir-cambio-al-fork.md) (fuera del core si es posible), con `Origen: comunidad` y el enlace en `FORK_CHANGES.md`.
5. **Atribución:** conservar los avisos de copyright del código original.
6. **Actualizar** la decisión final en `fork/COMMUNITY_MECHANISMS.md`.
