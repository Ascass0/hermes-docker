from tests.fork.evals.helpers import inspect_container, new_sandbox, sh

# F-001: tasks do not share files.


def test_two_tasks_get_distinct_containers_without_shared_files(eval_image, socket_proxy):
    # verifies: F-001/AC-04
    first = new_sandbox(eval_image, docker_host=socket_proxy, task_id="iso-a")
    second = new_sandbox(eval_image, docker_host=socket_proxy, task_id="iso-b")
    try:
        assert first.container_id != second.container_id
        assert sh(first, "echo secret-a > /work/only-a.txt && cat /work/only-a.txt").stdout.strip() == "secret-a"
        assert sh(second, "test -e /work/only-a.txt").returncode != 0
        assert sh(second, "ls -A /work").stdout.strip() == ""
        for sandbox in (first, second):
            info = inspect_container(sandbox.container_id)
            assert info["Mounts"] == []
            assert info["HostConfig"]["Binds"] in (None, [])
            assert info["HostConfig"]["VolumesFrom"] in (None, [])
    finally:
        first.destroy()
        second.destroy()
