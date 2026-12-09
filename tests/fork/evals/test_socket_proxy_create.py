# F-001 (second delivery): create bodies the socket proxy must refuse against the real daemon (AC-14; ADR-005
# decision 4). `docker()` is an observer that goes straight to the daemon; the runner only gets `docker_host`.
import http.client
import json
import os
import socket
import tempfile
import uuid

import pytest

from tests.fork.container_runner.test_socket_proxy_policy import _create_body
from tests.fork.evals.helpers import EVAL_AGENT, docker, inspect_container, new_sandbox
from tests.fork.evals.proxy_harness import PROXY_LABEL_KEY
from tests.fork.evals.test_socket_proxy import _managed_ids
from tools.container_runner.docker_args import NAME_PREFIX
from tools.container_runner.labels import AGENT, build_labels, new_sandbox_id
from tools.container_runner.lifecycle import SandboxError


def _post(socket_proxy: str, path: str, body: dict) -> tuple[int, str]:
    class Unix(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX)
            self.sock.settimeout(30)
            self.sock.connect(socket_proxy[len("unix://"):])

    conn = Unix("proxy")
    try:
        conn.request("POST", path, body=json.dumps(body), headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        return response.status, json.loads(response.read() or b"{}").get("message", "")
    finally:
        conn.close()


# verifies: F-001/AC-14
def test_label_key_with_an_equals_sign_is_refused_and_nothing_is_created(eval_image, socket_proxy):
    sandbox_id = new_sandbox_id()
    body = _create_body()
    labels = build_labels(agent=EVAL_AGENT, subagent="default", task_id="proxy-label-key", sandbox_id=sandbox_id,
                          engine="local", runtime="default")
    labels[f"{AGENT}=x"] = labels.pop(AGENT)  # managed, but invisible to the reaper of any agent
    body.update(Image=eval_image, Labels=labels)
    before = _managed_ids()
    status, message = _post(socket_proxy, f"/v1.54/containers/create?name={NAME_PREFIX}{sandbox_id}", body)
    assert (status, message) == (403, "labels must not contain '=', line breaks or NUL")
    assert inspect_container(f"{NAME_PREFIX}{sandbox_id}") is None
    assert _managed_ids() == before


@pytest.fixture
def image_with_volume(eval_image):
    """A local image that declares ``VOLUME``, built from the eval image already present (no pull)."""
    tag = f"fork-evals-volume-{uuid.uuid4().hex[:12]}:latest"
    with tempfile.TemporaryDirectory(prefix="fork-evals-") as context:
        with open(os.path.join(context, "Dockerfile"), "w", encoding="utf-8") as dockerfile:
            dockerfile.write(f"FROM {eval_image}\nVOLUME /data\n")
        built = docker("build", "-q", "--pull=false", f"--label={PROXY_LABEL_KEY}=1", "-t", tag, context, timeout=300)
    try:
        if built.returncode != 0:
            pytest.skip(f"cannot build a local image with VOLUME: {built.stderr.strip()[-300:]}")
        digests = json.loads(docker("image", "inspect", "--format", "{{json .RepoDigests}}", tag).stdout or "null")
        if not digests:
            pytest.skip("the image store gives local builds no digest reference (classic store)")
        yield digests[0]
    finally:
        docker("image", "rm", "-f", tag)


# verifies: F-001/AC-14
def test_image_declaring_volumes_is_refused_and_no_volume_is_created(image_with_volume, socket_proxy):
    before_containers = _managed_ids()
    before_volumes = set(docker("volume", "ls", "-q").stdout.split())
    with pytest.raises(SandboxError, match="image declares volumes"):
        new_sandbox(image_with_volume, docker_host=socket_proxy, task_id="proxy-volume")
    assert _managed_ids() == before_containers
    assert set(docker("volume", "ls", "-q").stdout.split()) == before_volumes
