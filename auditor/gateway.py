"""The auditor's only way out of its container: a server on a unix socket, run by the host.

The container has no network. It reaches this gateway through the socket, and the gateway
answers only the routes in ROUTES: the model, and the Hugging Face tool (hub.py). The secrets
stay on this side.

The model route forwards to OpenRouter with the configured model and upstream, whatever the
request says, and keeps the audit under its cost cap: before each call it reserves the most
the call could cost and refuses the call if that would pass the cap. Afterwards it records the
cost OpenRouter reports. Every call is written to a ledger (calls.jsonl) as it starts and as
it ends, so an audit's spend can be read even if the audit died: see recorded_cost.
"""
import errno
import http.server
import json
import os
import socket
import socketserver
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

OPENROUTER = "https://openrouter.ai/api/v1"
LEDGER = "calls.jsonl"
CALL_TIMEOUT = 900  # seconds without a byte from the model
LOOKUPS = 8  # tries to look up the cost of a call that reported none
SMALLEST_ANSWER = 256  # tokens; with money for less than this left, the cap is reached
FINAL_ANSWER = 8_000  # tokens: about what the findings take, with some thinking
# A token is rarely shorter than this many bytes, even in grids of digits.
BYTES_PER_TOKEN = 2
FORWARDED = ("messages", "tools", "tool_choice", "stream", "reasoning", "stop")
COUNTS = ("prompt_tokens", "cached_tokens", "cache_write_tokens", "completion_tokens")


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"  # an answer ends when the connection closes: streams pass as they come

    def address_string(self):
        return "auditor"

    def log_message(self, *args):
        pass

    def do_POST(self):
        route = ROUTES.get(self.path)
        if route is None:
            return self.refuse(404, "not a route of this gateway")
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        except ValueError:
            return self.refuse(400, "the request is not JSON")
        route(self.server.gateway, self, body)

    def refuse(self, status, message):
        self.answer(status, "application/json")
        self.write(json.dumps({"error": {"code": status, "message": message}}).encode())

    def answer(self, status, content_type):
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.end_headers()
        except OSError:
            pass  # the auditor has hung up

    def write(self, data):
        """Passes data on; False once the auditor has hung up."""
        try:
            self.wfile.write(data)
            self.wfile.flush()
            return True
        except OSError:
            return False


class _Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = False  # close() waits for a call in flight, so that its cost is recorded
    block_on_close = True


class Gateway:
    def __init__(self, socket_path, model, api_key, cost_cap, ledger, upstream=OPENROUTER, hub=None):
        self.model, self.cost_cap, self.upstream = model, cost_cap, upstream
        self.hub = hub
        self.capped = False  # a call was refused because of the cost cap
        self._finished = False
        self._key = api_key
        self._ledger = Path(ledger)
        self._lock = threading.Lock()
        self._calls = 0
        self._spent = 0.0
        self._reserved = {}
        self._totals = dict.fromkeys(COUNTS, 0)
        self._last = (0, 0)  # the last call's request bytes and prompt tokens
        self._server = _Server(str(socket_path), _Handler)
        self._server.gateway = self
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def near_cap(self):
        """Whether the cap leaves room for only about two more calls: time to ask for the answer."""
        price = self.model.price
        call = self._last[1] * price["cache_write"] / 1e6 + FINAL_ANSWER * price["output"] / 1e6
        return self._spent + 2 * call >= self.cost_cap

    def finish(self):
        """Answers no more calls: the audit has ended."""
        self._finished = True
        if self.hub:
            self.hub.close()

    def usage(self):
        """What the finished calls used, all told."""
        return {"calls": self._calls, **self._totals, "cost_usd": round(self._spent, 6)}

    def close(self):
        """Stops serving. Waits for a call in flight."""
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    # The model route

    def complete(self, handler, body):
        if self._finished:
            return handler.refuse(410, "the audit has ended")
        request = {key: body[key] for key in FORWARDED if key in body}
        request |= {
            "model": self.model.id,
            "provider": {"only": [self.model.provider], "allow_fallbacks": False,
                         "max_price": {"prompt": self.model.price["input"], "completion": self.model.price["output"]}},
            "usage": {"include": True},
        }
        size = len(json.dumps(request))
        call = self._reserve(size, body.get("max_tokens"))
        if call is None:
            return handler.refuse(402, "the audit's cost cap is reached")
        number, request["max_tokens"] = call
        started, answer = time.monotonic(), _Answer()
        status = None
        sent = True
        try:
            with self._open("/chat/completions", request) as response:
                status = response.status
                handler.answer(status, response.headers.get("Content-Type") or "application/json")
                listening = True
                while chunk := response.read1(65536):
                    answer.feed(chunk)
                    # If the auditor hangs up, read on: the end of the stream says what the call cost.
                    listening = listening and handler.write(chunk)
        except OSError as error:
            if status is None:
                sent = not _never_connected(error)
                handler.refuse(502, f"the model could not be reached: {error}")
        finally:
            self._settle(number, size, status, sent, answer.close(), time.monotonic() - started)

    # The Hugging Face route

    def read_hub(self, handler, body):
        if self._finished or self.hub is None:
            return handler.refuse(410, "the audit has ended" if self._finished else "there is no Hugging Face access")
        ok, text = self.hub.answer(body)
        handler.answer(200, "application/json")
        handler.write(json.dumps({"ok": ok, "text": text}).encode())

    def _open(self, path, body=None):
        request = urllib.request.Request(
            self.upstream + path, data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
        try:
            return urllib.request.urlopen(request, timeout=CALL_TIMEOUT)
        except urllib.error.HTTPError as error:
            return error  # an answer like any other

    def _reserve(self, size, max_tokens):
        """(call number, max_tokens) with the money set aside, or None if the cap leaves no room."""
        price = self.model.price
        with self._lock:
            last_size, last_tokens = self._last
            # What was sent before is known in tokens; only what is new is estimated.
            tokens = last_tokens + (size - last_size) / BYTES_PER_TOKEN if size >= last_size else size / BYTES_PER_TOKEN
            prompt = tokens * max(price["input"], price["cache_write"]) / 1e6
            room = self.cost_cap - self._spent - sum(self._reserved.values()) - prompt
            answer = min(max_tokens or self.model.max_output_tokens, self.model.max_output_tokens,
                         int(room / price["output"] * 1e6))
            if answer < SMALLEST_ANSWER:
                self.capped = True
                return None
            self._calls += 1
            number = self._calls
            self._reserved[number] = prompt + answer * price["output"] / 1e6
            self._write({"call": number, "started": time.time(), "reserved_usd": round(self._reserved[number], 6)})
            return number, answer

    def _settle(self, number, size, status, sent, answer, seconds):
        usage = answer["usage"]
        cost, source = usage.get("cost"), "reported"
        if cost is None and (not sent or status not in {None, 200}):
            cost = 0.0  # refused before any work
        if cost is None and answer["id"]:
            cost, source = self._look_up(answer["id"]), "looked up"
        details = usage.get("prompt_tokens_details") or {}
        counts = {"prompt_tokens": usage.get("prompt_tokens") or 0,
                  "cached_tokens": details.get("cached_tokens") or 0,
                  "cache_write_tokens": details.get("cache_write_tokens") or 0,
                  "completion_tokens": usage.get("completion_tokens") or 0}
        with self._lock:
            reserved = self._reserved.pop(number)
            if cost is None:
                cost, source = reserved, "assumed"  # the most it could have been
            self._spent += cost
            for name in COUNTS:
                self._totals[name] += counts[name]
            if counts["prompt_tokens"]:
                self._last = (size, counts["prompt_tokens"])
            self._write({"call": number, "id": answer["id"], "status": status, "seconds": round(seconds, 1), **counts,
                         "cost_usd": cost, "cost_source": source, "total_usd": round(self._spent, 6),
                         **({"error": answer["error"]} if answer["error"] else {})})

    def _look_up(self, generation):
        """The cost of a call that ended before it said so. OpenRouter knows it a few seconds later."""
        for attempt in range(LOOKUPS):
            try:
                with self._open(f"/generation?id={generation}") as response:
                    if response.status == 200:
                        return json.loads(response.read())["data"]["total_cost"]
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(min(2 ** attempt, 10))
        return None

    def _write(self, record):
        with self._ledger.open("a") as file:
            file.write(json.dumps(record) + "\n")
            file.flush()
            os.fsync(file.fileno())


def _never_connected(error):
    """Whether a request failed before anything was sent, so that it cannot have cost anything."""
    reason = getattr(error, "reason", error)
    return isinstance(reason, (ConnectionRefusedError, socket.gaierror)) or getattr(reason, "errno", None) in {
        errno.ENETUNREACH, errno.EHOSTUNREACH}


# What the auditor can reach. A new route is a function (gateway, handler, request body).
ROUTES = {"/v1/chat/completions": Gateway.complete, "/hub": Gateway.read_hub}


class _Answer:
    """Picks the generation ID, the usage and any error out of a model answer as it streams by."""

    def __init__(self):
        self.found = {"id": None, "usage": {}, "error": None}
        self.rest = b""
        self.streamed = False

    def feed(self, chunk):
        self.rest += chunk
        while b"\n" in self.rest:
            line, rest = self.rest.split(b"\n", 1)
            if line.startswith((b"data:", b":")):
                self.streamed = True
            elif line.strip() and not self.streamed:
                return  # one JSON document, perhaps on many lines: read it at the end
            self.rest = rest
            if line.startswith(b"data:"):
                self._read(line[5:])

    def close(self):
        if not self.streamed:
            self._read(self.rest)
        return self.found

    def _read(self, text):
        try:
            data = json.loads(text)
        except ValueError:
            return
        if isinstance(data, dict):
            self.found["id"] = data.get("id") or self.found["id"]
            self.found["usage"] = data.get("usage") or self.found["usage"]
            self.found["error"] = data.get("error") or self.found["error"]


def recorded_cost(directory):
    """US$ spent by the audit in this directory, finished or not.

    A call that started but never ended (the process died) counts at what was reserved for it.
    """
    costs = {}
    try:
        lines = (Path(directory) / LEDGER).read_text().splitlines()
    except FileNotFoundError:
        return 0.0
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue  # a line cut off by a crash
        costs[record["call"]] = record.get("cost_usd", record.get("reserved_usd"))
    return sum(costs.values())
