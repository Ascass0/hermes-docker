# F-011 · Red con egreso controlado

- Estado: borrador
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: ADR-002, ADR-006
- Sustituye a: —
- Seguridad: entrada externa (tráfico del objetivo), datos sensibles (capturas, clave de la CA), aislamiento de red entre tareas
- Enmienda 2026-12-24: prefijo `container-runner` y «proyectos consumidores» ([ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)); no cambia el sentido de ningún criterio.

## Contexto

- La red de un sandbox la construye el runner a partir del contrato (F-001): aplicar el scope en la red solo puede hacerse ahí.
- Un proxy HTTP no ve TCP/UDP en bruto (escaneos, exploits de red): el control es L3/L4 y la grabación L7 se suma encima.
- Contexto de la serie: [10](../10-uso-mixto-ciberseguridad.md), [ADR-002](../producto/ADR-002-el-scope-de-un-engagement-es-una-propiedad-de-la-red.md).

## Objetivo

- Un sandbox solo alcanza los destinos del scope vigente de su engagement, y lo que hace en la red queda registrado.

## Fuera de alcance

- Definir el scope: lo escribe un humano, en un proyecto consumidor o en un fichero.
- Una pasarela compartida por engagement: rompe el aislamiento entre tareas.

## Comportamiento

- Flag: `delegation.egress.enabled` (por defecto `false`). Requiere F-013 y F-015.
- Modo de red nuevo en el contrato; `network` sigue siendo clave bloqueada (un agente puede fijar `mode: none`; ningún contrato puede ampliarlo):

```yaml
network:
  mode: controlled          # none (por defecto) | controlled
  record: l7                # none | metadata | l7
  rate_limit: { pps: 200, conns_per_s: 20 }
  capabilities: [NET_RAW]   # solo si el tipo lo necesita (p. ej. escaneo SYN)
```

Pasarela por tarea que comparte el espacio de red con el sandbox:

| Paso | Regla |
|---|---|
| 1 | El runner crea primero la pasarela (`container-runner.kind=egress`, `NET_ADMIN`), conectada a la red de salida del engine |
| 2 | Carga nftables: política `drop` en `OUTPUT`, allowlist de IPs/CIDR y puertos del scope, `limit rate` según `rate_limit`; con `record: l7`, redirección de 80/443 al proxy transparente |
| 3 | DNS: el sandbox solo resuelve por el resolvedor de la pasarela; los dominios del scope se resuelven ahí y sus IPs se añaden a un set de nftables; un dominio fuera del scope no resuelve |
| 4 | El sandbox se crea con `--network container:<pasarela>`, sin `NET_ADMIN` (`--cap-drop ALL` de F-001): no puede modificar las reglas. Los raw sockets (`NET_RAW`) también pasan por `OUTPUT` |
| 5 | Cada bloqueo genera `egress.deny` en F-015 y una métrica por engagement |
| 6 | La pasarela se destruye con el sandbox (paso 7 de F-001); el reaper también las limpia |

Origen del scope, interfaz `ScopeProvider`:

| Operación | Función |
|---|---|
| `get(engagement)` | Devuelve `{allow: [cidr\|dominio:puertos], deny: [...], window: {from, to}, rate_limit}` |
| `version(engagement)` | Hash del scope vigente, registrado en F-015 |

- Implementación incluida: `FileScopeProvider` (YAML por engagement, fuera de cualquier montaje del sandbox). Un proyecto consumidor puede aportar otra; la regla no cambia: solo escritura humana.
- `deny` prevalece sobre `allow`. Fuera de la ventana temporal, el scope es vacío.
- Scope vacío o no disponible: los tipos con `mode: controlled` quedan no disponibles y salen del enum de `delegate_task`, con el mecanismo de F-010. Nunca se degrada a `none` en silencio ni a red abierta.

Grabación:

| `record` | Qué se graba |
|---|---|
| `metadata` | SNI, IP, puerto, bytes y duración por conexión, sin descifrar |
| `l7` | Interceptación TLS con una CA por engagement. En el trust store del sandbox solo va el certificado público; la clave privada solo vive en la pasarela. Las conexiones con pinning o trust store propio quedan en `metadata` y se registra |

- Las capturas (HAR o pcap) las recoge el runner al terminar, entran en el manifiesto con hash y cuentan para `max_size` (F-006).

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Scope vacío, no disponible o fuera de ventana | Los tipos `controlled` salen del enum; no se crea red | AC-06 |
| FM-02 | La pasarela no se crea o no carga las reglas | La tarea falla; no se crea el sandbox | AC-10 |
| FM-03 | Un runtime no aplica las reglas de la pasarela al tráfico del sandbox | Ese runtime no se marca compatible con `controlled`; el tipo no está disponible | AC-11 |
| FM-04 | Un destino fuera de scope | El paquete se descarta y se registra `egress.deny` | AC-02, AC-03 |
| FM-05 | Engine remoto sin pasarela, CA o scope transferidos | El tipo no está disponible en ese engine | AC-14 |

## Criterios de aceptación

- **AC-01**: MIENTRAS `delegation.egress.enabled` sea `false`, el runner DEBE comportarse como F-001 y rechazar `mode: controlled`.
- **AC-02** [SEG]: CUANDO un sandbox `controlled` accede a un destino en scope, la red DEBE permitirlo por TCP, UDP e ICMP.
- **AC-03** [SEG]: SI un sandbox `controlled` accede a un destino fuera de scope, ENTONCES la red DEBE bloquearlo por TCP, UDP, ICMP y escaneo SYN con `NET_RAW`, y registrar `egress.deny`.
- **AC-04** [SEG]: El sandbox NO DEBE poder ejecutar `nft` ni cambiar rutas.
- **AC-05** [SEG]: SI un dominio está fuera del scope, ENTONCES el resolvedor de la pasarela NO DEBE resolverlo, y un resolvedor externo (`8.8.8.8:53`) DEBE estar bloqueado.
- **AC-06** [SEG]: SI el scope está vacío, no disponible o fuera de ventana, ENTONCES el tipo `controlled` DEBE salir del enum de `delegate_task` y NO DEBE degradarse a `none` ni a red abierta.
- **AC-07**: El sandbox DEBE respetar `rate_limit`, medido en la pasarela.
- **AC-08** [SEG]: CUANDO un engagement pasa a `halted`, el sistema DEBE cortar el tráfico en curso en menos de 30 s.
- **AC-09** [SEG]: `deny` DEBE prevalecer sobre `allow`.
- **AC-10** [SEG]: SI la pasarela no se crea o no carga sus reglas, ENTONCES el runner NO DEBE crear el sandbox.
- **AC-11** [SEG]: El runtime DEBE marcarse compatible con `controlled` solo si un eval de aislamiento demuestra que las reglas se aplican a su tráfico.
- **AC-12**: CUANDO el sandbox es `controlled`, el runner DEBE comprobar `NetworkMode=container:<pasarela>` en `docker inspect` en lugar de `none`.
- **AC-13** [SEG]: CUANDO `record` es `l7`, la clave privada de la CA NO DEBE estar en el sandbox.
- **AC-14**: SI el engine es remoto, ENTONCES el runner DEBE crear la pasarela en ese engine y transferir la CA y el scope.
- **AC-15**: CUANDO la tarea termina, el runner DEBE incluir las capturas en el manifiesto con hash y contarlas para `max_size`.
- **AC-16** [SEG]: El runner NO DEBE permitir que un contrato ni el modelo amplíen `network.mode` ni `network.capabilities` fijados por el agente.

## Notas

- Preguntas abiertas, a resolver en la validación inicial:
  1. `--network container:` con `runsc` y `kata`: gVisor tiene su pila de red y Kata una VM con su kernel. Alternativa: red interna (`--internal`) con la pasarela como única ruta. Ningún runtime es compatible sin eval.
  2. Engines remotos (F-010): la pasarela debe crearse en el mismo engine; revisar con `artifacts: transfer`.
  3. IPv6: las reglas deben cubrirlo o desactivarlo en la pasarela.
  4. Coste: una pasarela por tarea duplica los contenedores; medir la latencia de arranque y fijar `weight` en F-007.
  5. Riesgo de conflicto con upstream: medio (creación de contenedores, que también toca F-001).
  6. Pasarela y sandbox comparten espacio de red: el sandbox ve los puertos locales de la pasarela y el proxy transparente puede redirigirse a sí mismo; excluir el tráfico de la pasarela por uid o marca y cerrar sus puertos de escucha al sandbox.
- Modifica F-001 (paso previo de la pasarela), F-002 (claves bloqueadas `network.mode` y `network.capabilities`) y F-010 (columna «compatible con `controlled`» por runtime).
