"""The gateway: the auditor's only way out, which holds the key and stops at the cost cap."""
import http.client
import http.server
import json
import socket
import threading
import time

import pytest

from auditor.gateway import Gateway, recorded_cost
from auditor.settings import ModelSettings

SETTINGS = ModelSettings(id="org/model", provider="org", reasoning_effort="high", context_tokens=1000,
                         max_output_tokens=10_000,
                         price={"input": 4, "output": 20, "cache_read": 0.2, "cache_write": 5})


@pytest.fixture
def upstream():
    """Stands in for OpenRouter: every completion costs `server.cost` US$."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.reply(json.dumps({"data": {"total_cost": self.server.cost}}))

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.requests.append((self.path, self.headers.get("Authorization"), body))
            time.sleep(self.server.delay)
            chunks = [{"id": "gen-1", "choices": [{"delta": {"content": "hi"}}]}]
            if self.server.report_usage:
                chunks.append({"id": "gen-1", "choices": [], "usage": {
                    "prompt_tokens": 100, "completion_tokens": 7, "cost": self.server.cost,
                    "prompt_tokens_details": {"cached_tokens": 60, "cache_write_tokens": 30}}})
            self.reply("".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks) + "data: [DONE]\n\n")

        def reply(self, text):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(text.encode())

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.cost, server.report_usage, server.requests, server.delay = 0.01, True, [], 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def start(upstream, tmp_path):
    started = []

    def start(cost_cap=1.0):
        gateway = Gateway(tmp_path / "s", SETTINGS, "the-key", cost_cap, tmp_path / "calls.jsonl",
                          upstream=f"http://127.0.0.1:{upstream.server_port}/api/v1")
        started.append(gateway)
        return gateway

    yield start
    for gateway in started:
        gateway.close()


def call(tmp_path, body=None, path="/v1/chat/completions"):
    connection = http.client.HTTPConnection("gateway")
    connection.sock = socket.socket(socket.AF_UNIX)
    connection.sock.connect(str(tmp_path / "s"))
    connection.request("POST", path, json.dumps(body or {"model": "org/model", "messages": [], "stream": True}))
    response = connection.getresponse()
    return response.status, response.read().decode()


def test_a_call_is_forwarded_with_the_key_and_its_cost_recorded(start, upstream, tmp_path):
    gateway = start()
    status, text = call(tmp_path)
    assert (status, "hi" in text) == (200, True)
    assert upstream.requests[0][:2] == ("/api/v1/chat/completions", "Bearer the-key")
    assert gateway.usage() == {"calls": 1, "prompt_tokens": 100, "cached_tokens": 60, "cache_write_tokens": 30,
                               "completion_tokens": 7, "cost_usd": 0.01}
    assert recorded_cost(tmp_path) == 0.01


def test_the_auditor_cannot_choose_another_model_or_upstream(start, upstream, tmp_path):
    start()
    call(tmp_path, {"model": "org/dearer", "models": ["x"], "provider": {"only": ["y"]}, "plugins": [{"id": "web"}],
                    "messages": [], "stream": True, "max_tokens": 10**9})
    body = upstream.requests[0][2]
    assert (body["model"], body["provider"]["only"], body["max_tokens"]) == ("org/model", ["org"], 10_000)
    assert "models" not in body and "plugins" not in body


def test_nothing_but_the_model_route_is_served(start, upstream, tmp_path):
    start()
    assert call(tmp_path, path="/v1/credits")[0] == 404
    assert call(tmp_path, path="http://example.org/")[0] == 404
    assert upstream.requests == []


def test_a_call_that_could_pass_the_cap_is_not_sent(start, upstream, tmp_path):
    upstream.cost = 0.98
    gateway = start(cost_cap=1.0)
    assert call(tmp_path)[0] == 200
    assert not gateway.capped
    long = {"model": "org/model", "stream": True, "messages": [{"role": "user", "content": "x" * 10_000}]}
    assert call(tmp_path, long)[0] == 402
    assert gateway.capped
    assert len(upstream.requests) == 1


def test_near_the_cap_the_answer_is_kept_short_enough_to_fit(start, upstream, tmp_path):
    upstream.cost = 0.90
    start(cost_cap=1.0)
    call(tmp_path)
    call(tmp_path)
    assert 0 < upstream.requests[1][2]["max_tokens"] * 20e-6 <= 0.10


def test_a_call_without_reported_usage_is_looked_up(start, upstream, tmp_path):
    upstream.report_usage = False
    upstream.cost = 0.02
    gateway = start()
    call(tmp_path)
    gateway.close()
    assert gateway.usage()["cost_usd"] == 0.02


def test_a_call_cut_off_by_a_crash_counts_at_what_it_could_have_cost(tmp_path):
    (tmp_path / "calls.jsonl").write_text(
        '{"call": 1, "reserved_usd": 0.5}\n{"call": 1, "cost_usd": 0.1}\n{"call": 2, "reserved_usd": 0.7}\n')
    assert recorded_cost(tmp_path) == pytest.approx(0.8)
    assert recorded_cost(tmp_path / "never-started") == 0


def test_a_call_the_auditor_hung_up_on_still_gets_its_reported_cost(start, upstream, tmp_path):
    upstream.delay = 0.3
    gateway = start()
    connection = socket.socket(socket.AF_UNIX)
    connection.connect(str(tmp_path / "s"))
    body = json.dumps({"messages": [], "stream": True})
    connection.sendall(f"POST /v1/chat/completions HTTP/1.0\r\nContent-Length: {len(body)}\r\n\r\n{body}".encode())
    while not upstream.requests:
        time.sleep(0.01)
    connection.close()
    gateway.close()
    assert gateway.usage()["cost_usd"] == 0.01


def test_once_finished_no_more_calls_are_sent(start, upstream, tmp_path):
    gateway = start()
    gateway.finish()
    assert call(tmp_path)[0] == 410
    assert upstream.requests == [] and not gateway.capped


def test_the_cap_is_near_while_there_is_still_room_to_answer(start, upstream, tmp_path):
    gateway = start(cost_cap=1.0)
    call(tmp_path)
    assert not gateway.near_cap
    upstream.cost = 0.75
    call(tmp_path)
    assert gateway.near_cap
    assert call(tmp_path)[0] == 200


def test_a_model_that_cannot_be_reached_costs_nothing(tmp_path):
    gateway = Gateway(tmp_path / "s", SETTINGS, "the-key", 1.0, tmp_path / "calls.jsonl", upstream="http://127.0.0.1:9")
    assert call(tmp_path)[0] == 502
    gateway.close()
    assert recorded_cost(tmp_path) == 0


class FakeHub:
    def answer(self, request):
        return request == {"action": "card"}, "[hub:1] text"

    def close(self):
        pass


def test_the_hub_route_answers_from_the_hub_until_the_audit_ends(start, tmp_path):
    gateway = start()
    assert call(tmp_path, {"action": "card"}, "/hub")[0] == 410
    gateway.hub = FakeHub()
    status, text = call(tmp_path, {"action": "card"}, "/hub")
    assert (status, json.loads(text)) == (200, {"ok": True, "text": "[hub:1] text"})
    gateway.finish()
    assert call(tmp_path, {"action": "card"}, "/hub")[0] == 410
