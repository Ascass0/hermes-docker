import json
import subprocess
import threading

import pytest

from tools.container_runner import labels, reaper, registry
from tools.container_runner.docker_cli import DockerUnavailable

NOW = 1_800_000_000.0
AGENT = "agent-a"


def _unused_run(*args, **kwargs):
    raise AssertionError("reap_orphans is replaced in this test")


def _iso(epoch):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.123456789Z")


def _info(cid, sandbox, *, agent=AGENT, managed="1", age=3600):
    found = {labels.AGENT: agent, labels.SANDBOX_ID: sandbox}
    if managed is not None:
        found[labels.MANAGED] = managed
    return {"Id": cid, "Created": _iso(NOW - age), "Config": {"Labels": found}}


class FakeDocker:
    def __init__(self, infos, failing_rm=(), raising_rm=None):
        self.infos, self.failing_rm, self.calls = infos, set(failing_rm), []
        self.raising_rm = raising_rm or {}

    def __call__(self, args, **_):
        self.calls.append(list(args))
        if args[0] == "ps":
            return subprocess.CompletedProcess(args, 0, "\n".join(i["Id"] for i in self.infos), "")
        if args[0] == "inspect":
            return subprocess.CompletedProcess(args, 0, json.dumps(self.infos), "")
        if args[-1] in self.raising_rm:
            raise self.raising_rm[args[-1]]
        code = 1 if args[-1] in self.failing_rm else 0
        return subprocess.CompletedProcess(args, code, "", "boom" if code else "")

    def removed(self):
        return [c[-1] for c in self.calls if c[0] == "rm"]


def _reap(fake, **kw):
    return reaper.reap_orphans(AGENT, run=fake, now=lambda: NOW, **kw)


@pytest.fixture(autouse=True)
def _clean():
    reaper.stop_reaper()
    yield
    reaper.stop_reaper()


# verifies: F-001/AC-12
def test_removes_orphan_of_its_agent():
    fake = FakeDocker([_info("c1", "a" * 32)])
    assert _reap(fake) == ["c1"]
    assert fake.removed() == ["c1"]
    assert ["rm", "-f", "c1"] in fake.calls


# verifies: F-001/AC-12
def test_keeps_active_sandbox():
    registry.register("b" * 32)
    try:
        fake = FakeDocker([_info("c1", "b" * 32)])
        assert _reap(fake) == []
        assert fake.removed() == []
    finally:
        registry.unregister("b" * 32)


# verifies: F-001/AC-12
def test_keeps_container_younger_than_grace():
    fake = FakeDocker([_info("young", "c" * 32, age=10), _info("old", "d" * 32, age=61)])
    assert _reap(fake, grace_seconds=60) == ["old"]


# verifies: F-001/AC-12
def test_never_touches_foreign_containers_and_filters_twice():
    fake = FakeDocker([
        _info("unmanaged", "e" * 32, managed=None),
        _info("managed0", "e" * 32, managed="0"),
        _info("other", "f" * 32, agent="agent-b"),
    ])
    assert _reap(fake) == []
    assert fake.removed() == []
    ps = fake.calls[0]
    assert ps[0] == "ps" and "-a" in ps
    assert f"label={labels.MANAGED}=1" in ps
    assert f"label={labels.AGENT}={AGENT}" in ps


# verifies: F-001/AC-12
def test_failed_rm_does_not_stop_the_rest(caplog):
    fake = FakeDocker([_info("c1", "1" * 32), _info("c2", "2" * 32)], failing_rm={"c1"})
    with caplog.at_level("WARNING"):
        assert _reap(fake) == ["c2"]
    assert fake.removed() == ["c1", "c2"]
    assert "could not remove" in caplog.text


RM_ERRORS = [subprocess.TimeoutExpired("docker", 60), OSError("gone"), DockerUnavailable("no docker")]


# verifies: F-001/AC-12
@pytest.mark.parametrize("error", RM_ERRORS)
def test_raising_rm_does_not_abort_the_pass(caplog, error):
    fake = FakeDocker([_info("c1", "1" * 32), _info("c2", "2" * 32)], raising_rm={"c1": error})
    with caplog.at_level("WARNING"):
        assert _reap(fake) == ["c2"]
    assert fake.removed() == ["c1", "c2"]
    assert "could not remove" in caplog.text


# verifies: F-001/AC-12
def test_nothing_listed_means_no_inspect():
    fake = FakeDocker([])
    assert _reap(fake) == []
    assert [c[0] for c in fake.calls] == ["ps"]


# verifies: F-001/AC-12
def test_ensure_reaper_started_is_idempotent_and_stoppable(monkeypatch):
    called = threading.Event()
    count = []

    def fake_reap(agent, **_):
        count.append(agent)
        called.set()
        return []

    monkeypatch.setattr(reaper, "reap_orphans", fake_reap)
    reaper.ensure_reaper_started(AGENT, interval_seconds=3600, run=_unused_run)
    first = reaper._thread
    reaper.ensure_reaper_started(AGENT, interval_seconds=3600, run=_unused_run)
    assert reaper._thread is first
    assert called.wait(5)
    reaper.stop_reaper()
    assert not first.is_alive()
    assert count == [AGENT]
