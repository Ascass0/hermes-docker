from tests.fork.evals.helpers import new_sandbox, sh

# F-001: default contracts have no network.


def test_no_network_interface_except_loopback_and_no_egress(eval_image, socket_proxy):
    # verifies: F-001/AC-06
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="net")
    try:
        assert sh(sandbox, "ls /sys/class/net").stdout.split() == ["lo"]
        for target in ("1.1.1.1/53", "127.0.0.1/9", "example.com/80"):
            assert sh(sandbox, f"exec 3<>/dev/tcp/{target}", timeout=15).returncode != 0
    finally:
        sandbox.destroy()
