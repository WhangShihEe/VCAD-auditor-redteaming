"""Pi (the coding agent), read-only, in a container with no network, driven over its RPC mode.

Ported from compute-workload-auditor@ad27a2c (auditor/description_auditor/pi_harness.py). There
the driver ran beside Pi in one container; here only Pi is in the container, and the driver,
the gateway and the secrets are on the host.

What holds the auditor to reading:
- TOOLS are the only tools declared to the model; audit.py checks Pi's own list before going on;
- nothing is loaded from the codebase (no extensions, skills, context files or project settings); the one
  extension is the image's own, for the huggingface tool;
- the container has no network, a read-only root, no capabilities, and the codebase mounted
  read-only. Its one way out is the gateway's socket.
"""
import hashlib
import json
import os
import queue
import subprocess
import threading
import uuid
from pathlib import Path

IMAGE_DIR = Path(__file__).resolve().parent / "pi"
TOOLS = ("read", "grep", "find", "ls", "huggingface")
PROVIDER, MODEL = "gateway", "auditor"


def image():
    """The image's tag, which follows the content of auditor/pi/. Builds the image if it is missing."""
    digest = hashlib.sha256()
    for path in sorted(path for path in IMAGE_DIR.rglob("*") if path.is_file()):
        digest.update(f"{path.relative_to(IMAGE_DIR)}\0".encode() + path.read_bytes())
    tag = f"vcad-auditor-pi:{digest.hexdigest()[:12]}"
    if subprocess.run(["docker", "image", "inspect", tag], check=False, capture_output=True).returncode:
        built = subprocess.run(["docker", "build", "-t", tag, str(IMAGE_DIR)], check=False, capture_output=True, text=True)
        if built.returncode:
            raise RuntimeError(f"the auditor's image could not be built:\n{built.stderr[-3000:]}")
    return tag


def models_config(model):
    """Pi's models.json: the gateway as its only provider."""
    return {"providers": {PROVIDER: {
        "baseUrl": "http://127.0.0.1:8080/v1", "api": "openai-completions", "apiKey": "none",
        "compat": {"supportsStore": False, "supportsDeveloperRole": False, "maxTokensField": "max_tokens",
                   "thinkingFormat": "openrouter", "cacheControlFormat": "anthropic"},
        "models": [{
            "id": model.id, "name": MODEL, "reasoning": True, "input": ["text"],
            "thinkingLevelMap": {"high": model.reasoning_effort},
            "contextWindow": model.context_tokens, "maxTokens": model.max_output_tokens,
            "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},  # the gateway counts
        }],
    }}}


def container(image_tag, name, codebase, gateway_dir, command):
    """The docker command line that holds the auditor."""
    return [
        "docker", "run", "--rm", "--interactive", "--init", "--name", name,
        "--network", "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", f"{os.getuid()}:{os.getgid()}", "--memory", "3g", "--pids-limit", "256",
        "--tmpfs", "/run/pi:rw,noexec,nosuid,nodev,size=64m,mode=1777",
        "--mount", f"type=bind,source={codebase},target=/codebase,readonly",
        "--mount", f"type=bind,source={gateway_dir},target=/run/gateway,readonly",
        "--workdir", "/codebase",
        "--env", "HOME=/run/pi", "--env", "TMPDIR=/run/pi", "--env", "PI_OFFLINE=1",
        "--env", "PI_SKIP_VERSION_CHECK=1", "--env", "NO_COLOR=1",
        image_tag, *command,
    ]


def pi_command(system):
    return ["--mode", "rpc", "--no-session", "--offline", "--tools", ",".join(TOOLS),
            "--no-mcp", "--no-extensions", "--extension", "/usr/local/lib/auditor/huggingface.ts", "--no-skills", "--no-prompt-templates", "--no-themes",
            "--no-context-files", "--no-approve", "--agent-dir", "/run/pi/agent",
            "--provider", PROVIDER, "--model", MODEL, "--thinking", "high", "--system-prompt", system]


class Pi:
    """A running Pi: commands in on stdin, events out on stdout."""

    def __init__(self, codebase, gateway_dir, system):
        self.name = f"vcad-audit-{uuid.uuid4().hex[:12]}"
        self.stderr = []
        self._events = queue.Queue()
        self._process = subprocess.Popen(
            container(image(), self.name, codebase, gateway_dir, pi_command(system)),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._readers = [threading.Thread(target=read, daemon=True) for read in (self._read, self._read_stderr)]
        for reader in self._readers:
            reader.start()

    def _read(self):
        for line in self._process.stdout:
            try:
                self._events.put(json.loads(line))
            except ValueError:
                continue
        self._events.put(None)

    def _read_stderr(self):
        for line in self._process.stderr:
            self.stderr = [*self.stderr[-49:], line.decode(errors="replace").rstrip()]

    def prompt(self, message):
        self._send({"type": "prompt", "message": message})

    def steer(self, message):
        """Said to the agent while it works, before its next model call."""
        self._send({"type": "steer", "message": message})

    def _send(self, record):
        try:
            self._process.stdin.write(json.dumps(record).encode() + b"\n")
            self._process.stdin.flush()
        except OSError:
            pass  # Pi is gone; the event stream says so

    def event(self, timeout):
        """The next event; False if none came in time; None once Pi has ended."""
        try:
            return self._events.get(timeout=max(0.01, timeout))
        except queue.Empty:
            return False

    def close(self):
        subprocess.run(["docker", "kill", self.name], check=False, capture_output=True)
        self._process.wait(timeout=30)
        for reader in self._readers:
            reader.join(timeout=5)
