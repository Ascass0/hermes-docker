from tests.fork.evals.helpers import inspect_container, new_sandbox, sh, wait_until

# F-001: the init reaps orphaned children.

SPAWN = "for i in 1 2 3; do sh -c 'sleep 300 & echo $!'; done"
ZOMBIES = "grep -l '^State:.*Z' /proc/[0-9]*/status 2>/dev/null; true"


def test_init_is_pid_one_and_no_defunct_after_killing_children(eval_image, socket_proxy):
    # verifies: F-001/AC-11
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="zombies")
    try:
        assert inspect_container(sandbox.container_id)["HostConfig"]["Init"] is True
        assert sh(sandbox, "cat /proc/1/comm").stdout.strip() not in ("sleep", "bash", "sh")
        pids = sh(sandbox, SPAWN).stdout.split()
        assert len(pids) == 3
        assert sh(sandbox, f"kill -9 {' '.join(pids)}").returncode == 0
        gone = wait_until(lambda: sh(sandbox, f"ls /proc | grep -x -e {' -e '.join(pids)}; true").stdout.strip() == "")
        assert gone, "killed children were never reaped"
        assert sh(sandbox, ZOMBIES).stdout.strip() == ""
        assert "<defunct>" not in sh(sandbox, "for p in /proc/[0-9]*; do cat $p/cmdline 2>/dev/null; done").stdout
    finally:
        sandbox.destroy()
