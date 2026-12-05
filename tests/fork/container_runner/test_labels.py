# F-001: lifecycle labels and sandbox identifiers (no Docker).
import pytest

from tools.container_runner import labels as lb

SID = "a" * 32


def _build(**over):
    kw = dict(agent="default", subagent="researcher", task_id="t-1", sandbox_id=SID,
              engine="local", runtime="default")
    return lb.build_labels(**{**kw, **over})


def test_labels_are_complete():
    # verifies: F-001/AC-02
    got = _build()
    assert set(got) == set(lb.REQUIRED_LABELS)
    assert got[lb.MANAGED] == "1" and got[lb.KIND] == "subagent"
    assert got[lb.SANDBOX_ID] == SID and got[lb.ENGINE] == "local" and got[lb.RUNTIME] == "default"


# unit: tools.container_runner (labels)
def test_values_are_sanitized_and_bounded():
    got = _build(task_id="a b/c:d" + "x" * 100)
    assert got[lb.TASK_ID].startswith("a_b_c_d")
    assert len(got[lb.TASK_ID]) == 63


# unit: tools.container_runner (labels)
def test_colliding_task_ids_keep_distinct_sandbox_ids():
    one, two = _build(task_id="a/b", sandbox_id="1" * 32), _build(task_id="a:b", sandbox_id="2" * 32)
    assert one[lb.TASK_ID] == two[lb.TASK_ID]
    assert one[lb.SANDBOX_ID] != two[lb.SANDBOX_ID]


# unit: tools.container_runner (labels)
def test_empty_value_is_rejected():
    with pytest.raises(lb.LabelError):
        _build(agent="")


# unit: tools.container_runner (labels)
@pytest.mark.parametrize("bad", ["", "short", "A" * 32, "g" * 32, "a" * 33])
def test_bad_sandbox_id_is_rejected(bad):
    with pytest.raises(lb.LabelError):
        _build(sandbox_id=bad)


# unit: tools.container_runner (labels)
def test_new_sandbox_id_is_unique_hex():
    one, two = lb.new_sandbox_id(), lb.new_sandbox_id()
    assert one != two
    assert lb.build_labels(agent="a", subagent="s", task_id="t", sandbox_id=one,
                           engine="local", runtime="default")
