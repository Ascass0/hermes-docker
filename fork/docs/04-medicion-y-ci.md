# 04 · Medición y CI

## Medición separada

| Nivel | Pregunta | Dónde |
|---|---|---|
| Fork | ¿El mecanismo funciona y no rompe nada? | Tests y evals de este repo |
| Proyecto consumidor | ¿El cambio mejora sus agentes? | Evals de calidad de cada proyecto consumidor |

## CI del fork

### Estado actual

| Elemento | Estado |
|---|---|
| GitHub Actions | Activado; solo acciones propiedad de GitHub; `GITHUB_TOKEN` de solo lectura |
| Workflows de upstream | Desactivados uno a uno en GitHub (`disabled_manually`); los ficheros no se tocan |
| [`secrets.yml`](../../.github/workflows/secrets.yml) | Propio del fork, generado por claude-methodology: `gitleaks` en cada PR y en cada push a `main` y `development` |
| `ci.required` | `true`: `mth integrate` no fusiona sin la CI en verde |
| Protección de rama | `main` (ruleset `claude-methodology`): solo PR con merge commit, sin borrado ni force-push y con el check `gitleaks` obligatorio. `development` (ruleset `claude-methodology-development`): sin borrado ni force-push ([ADR-007](producto/ADR-007-development-sin-pr-obligatorio.md)) |
| Workflows de externos | Requieren aprobación manual (`all_external_contributors`) |
| `commands.test` | [`fork/scripts/fork_tests.sh`](../scripts/fork_tests.sh): subconjunto acotado de upstream (delegación, backend Docker de terminal, toolsets y MCP, con dobles; 66 ficheros, 1169 tests, ~1 min) más `tests/fork`. La suite completa de upstream tarda cerca de una hora y no entra en el gate |
| Evals con Docker, `runsc`, `kata` | En local con [`fork/scripts/fork_evals.sh`](../scripts/fork_evals.sh); fuera del gate; no hay runner propio. Cubren hoy los de F-001: ciclo de vida, aislamiento, secretos, red, reaper, zombis y proxy del socket |

Lo que lista [En cada PR](#en-cada-pr) entra en la CI cuando exista `commands.test` y los tests propios en `tests/fork/`.

### En cada PR

1. Tests de upstream que siguen aplicando a las rutas mantenidas.
2. Tests propios de cada cambio F-xxx.
3. Validación de que cada F-xxx tiene su entrada en `FORK_CHANGES.md`.
4. Construcción de la imagen candidata.

### Evals del mecanismo

Verifican el comportamiento del runner con contenedores reales:

| Eval | Comprobación |
|---|---|
| Ciclo de vida | El contenedor se crea al delegar y se elimina al terminar, también con error, timeout y cancelación |
| Aislamiento | El sandbox no ve los artefactos de otras tareas |
| Secretos | El entorno del sandbox no contiene claves ni tokens |
| Red | Un contrato con `network: none` no tiene salida |
| Contrato | Un contrato que amplía claves bloqueadas se rechaza al arrancar |
| Enum | `delegate_task` rechaza un tipo de subagente inexistente |
| Filtrado | El subagente no ve tools ni MCPs fuera de su contrato |
| MCP | Un MCP arranca en la primera llamada, se para tras `idle_ttl` y no queda huérfano |
| Artefactos | El manifiesto es correcto; el límite de tamaño se aplica |
| Capacidad | Con el límite alcanzado, las tareas esperan en cola |
| Reaper | Los contenedores huérfanos y los artefactos expirados se limpian |
| Zombis | No se acumulan procesos `<defunct>` en el sandbox |
| Proxy del socket | El runner funciona a través del proxy y este rechaza lo que no está permitido; ningún contenedor monta `docker.sock` |
| Entorno por defecto | Sin F-010 o sin catálogo, el sandbox se crea igual que con F-001 |
| Runtime | El sandbox corre con el runtime resuelto (comprobado en `docker inspect`, no en lo que diga el propio sandbox) |
| Sin degradación | Si el runtime exigido no está registrado, el tipo queda no disponible y no se crea ningún sandbox con otro runtime |
| Disponibilidad | Un engine caído retira solo sus tipos del enum; el resto de tipos sigue funcionando |
| Nivel mínimo | Un contrato por debajo del `min_isolation` del agente se rechaza al arrancar |
| Engine remoto | Los artefactos se transfieren, el manifiesto es correcto y el reaper limpia en ese engine |
| Engagements (F-013) | `halt` deja cero contenedores etiquetados en menos de 30 s, también con el agente congelado, y no concede permisos tras reiniciar |
| Egreso controlado (F-011) | Un sandbox `controlled` alcanza lo que está en scope y nada más (TCP, UDP, ICMP, SYN), por cada runtime; sin eval no hay marca `controlled` |
| Auditoría (F-015) | Cada `exec` deja un par `start/end` y una línea alterada rompe la cadena |
| Aprobación (F-012) | Se respeta el orden de las reglas, el timeout deniega y un contrato no relaja al agente |

## Criterio de publicación

Publicar una versión depende solo de los tests y evals de este repo ([ADR-006](producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)). Una regresión en ellos bloquea la publicación. Los cambios F-011 a F-015 no se publican sin que pasen los evals de aislamiento de red y de engagements ([10](10-uso-mixto-ciberseguridad.md)).

Cada proyecto consumidor ejecuta sus propios evals al actualizar.

## Métricas por cambio

Cada cambio del fork va detrás de un flag: cada proyecto consumidor puede ejecutar sus evals con y sin el cambio y medir su efecto aislado.
