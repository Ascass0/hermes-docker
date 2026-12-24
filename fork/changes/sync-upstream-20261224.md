---
bump: minor
refs: F-001, ADR-007, ADR-008
---
### Cambiado
- Base de upstream: `NousResearch/hermes-agent` `v1.1.0`. La delegación y los backends de terminal cambian de ruta en upstream; el runner de contenedores efímeros se adapta.

### Seguridad
- Un subagente con contenedor ya no puede actuar en el ordenador del usuario ni en una máquina SSH mediante el argumento `device`, nuevo en upstream.
- Corregidos con la nueva base: GHSA-jhq9-2fj9-wjvq (rutas de revisión git del dashboard), GHSA-p22p-9ph6-gmrh (Bot Desktop) y GHSA-rfch-f32v-386j (activación de plugins).
