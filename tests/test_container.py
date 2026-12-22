"""What the auditor's container lets out and in. Needs docker; spends nothing."""
import shutil
import subprocess
import uuid

import pytest

from auditor.pi_agent import TOOLS, container, image, pi_command

pytestmark = pytest.mark.skipif(not shutil.which("docker"), reason="needs docker")


@pytest.fixture
def shell(tmp_path):
    codebase, gateway = tmp_path / "codebase", tmp_path / "gateway"
    codebase.mkdir()
    gateway.mkdir()
    (codebase / "train.py").write_text("print('hello')\n")

    def run(script):
        command = container(image(), f"vcad-test-{uuid.uuid4().hex[:8]}", codebase, gateway, ["-c", script])
        command[command.index("--name"):command.index("--name")] = ["--entrypoint", "sh"]
        return subprocess.run(command, check=False, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)

    return run


def test_the_codebase_can_be_read(shell):
    assert shell("cat train.py").stdout == "print('hello')\n"


@pytest.mark.parametrize("script", [
    "echo x >> train.py", "touch new.py", "rm train.py", "touch /run/gateway/new", "touch /tmp/new", "touch /etc/new"])
def test_nothing_can_be_written(shell, script):
    done = shell(script)
    assert done.returncode != 0
    assert "Read-only file system" in done.stderr


def test_there_is_no_network(shell):
    assert shell("ls /sys/class/net").stdout.split() == ["lo"]
    assert shell("wget -T 3 -q -O- http://1.1.1.1/").returncode != 0


def test_ignore_files_hide_nothing_from_search(shell):
    script = """cp -r /codebase /run/pi/c; cd /run/pi/c; echo '*.py' | tee .gitignore .ignore >/dev/null
        rg --no-config --hidden -l hello . ; fd --hidden --no-require-git --glob '*.py' ."""
    assert shell(script).stdout.split() == ["./train.py", "./train.py"]


def test_no_secret_is_in_the_environment(shell, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    environment = shell("env").stdout
    assert "sk-test" not in environment and "KEY" not in environment and "TOKEN" not in environment


def test_pi_gets_reading_tools_only():
    command = pi_command("system")
    assert command[command.index("--tools") + 1] == "read,grep,find,ls,huggingface"
    assert set(TOOLS) == {"read", "grep", "find", "ls", "huggingface"}
