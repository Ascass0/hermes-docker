# Despliegue de referencia del proxy del socket

Ver ADR-005 y la «Segunda entrega» de F-001. Solo `socket-proxy` monta el socket del daemon; el agente comparte con él el volumen `container-runner-proxy` y habla con `proxy.sock`.

```sh
export DOCKER_GID=$(stat -c %g /var/run/docker.sock)
export HERMES_IMAGE=<imagen-del-agente>
# opcional: DOCKER_SOCKET=/ruta/al/socket-del-daemon
docker compose -f fork/deploy/compose.yaml up -d --build
```

Actualización desde un prefijo anterior: antes de levantar este despliegue, baja el antiguo con su compose anterior (`docker compose ... down`) y elimina sus contenedores gestionados. Ni el reaper ni el proxy nuevos los ven, y el proxy antiguo seguiría con el socket montado.

Configuración del agente:

```yaml
delegation:
  container_runner:
    enabled: true
    docker_host: unix:///run/container-runner/proxy.sock
```

El proxy no tiene red, corre como usuario 10001, con sistema de ficheros de solo lectura y sin capacidades.

El proxy crea `proxy.sock` con modo 0660 y grupo 10001, así que el servicio `agent` recibe ese grupo con `group_add: ["10001"]`. El volumen no se monta `:ro`: conectarse a un socket Unix exige permiso de escritura sobre él.
