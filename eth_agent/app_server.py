"""Minimal newline-delimited JSON RPC Codex App Server client (stdlib only)."""
import json
import queue
import subprocess
import threading
import time


class AppServer:
    def __init__(self, executable="codex", timeout=120):
        self.timeout = timeout
        self.proc = subprocess.Popen(
            [executable, "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", bufsize=1,
        )
        self.messages = queue.Queue()
        self.errors = []
        self.seq = 0
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._stderr, daemon=True).start()
        try:
            self.request("initialize", {"clientInfo": {
                "name": "eth_evidence_agent", "version": "1.0.0"}})
            self.send({"method": "initialized", "params": {}})
        except Exception:
            self.close()
            raise

    def _stderr(self):
        for line in self.proc.stderr:
            self.errors.append(line.rstrip())
            self.errors[:] = self.errors[-20:]

    def _read(self):
        try:
            for line in self.proc.stdout:
                try:
                    self.messages.put(json.loads(line))
                except json.JSONDecodeError:
                    continue
        finally:
            self.messages.put({"_closed": True})

    def send(self, payload):
        self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def receive(self, deadline):
        try:
            msg = self.messages.get(timeout=max(0, deadline - time.monotonic()))
        except queue.Empty:
            raise TimeoutError("Codex App Server 超时") from None
        if msg.get("_closed"):
            raise RuntimeError("App Server 已退出：" + "\n".join(self.errors))
        # This application never approves command execution or file modifications.
        if "id" in msg and "method" in msg:
            self.send({"id": msg["id"], "error": {
                "code": -32601, "message": "This client supports research planning only"}})
        return msg

    def request(self, method, params):
        self.seq += 1
        request_id = self.seq
        self.send({"id": request_id, "method": method, "params": params})
        deadline = time.monotonic() + self.timeout
        while True:
            msg = self.receive(deadline)
            if msg.get("id") == request_id and "method" not in msg:
                if "error" in msg:
                    raise RuntimeError(json.dumps(msg["error"], ensure_ascii=False))
                return msg["result"]

    def complete(self, prompt, model=None):
        params = {"approvalPolicy": "never", "sandbox": "read-only",
                  "ephemeral": True}
        if model:
            params["model"] = model
        thread = self.request("thread/start", params)["thread"]["id"]
        # Notifications may precede the turn/start response, so consume both in one loop.
        self.seq += 1
        rid = self.seq
        self.send({"id": rid, "method": "turn/start", "params": {
            "threadId": thread, "input": [{"type": "text", "text": prompt}]}})
        deadline = time.monotonic() + self.timeout
        texts = []
        deltas = []
        while True:
            msg = self.receive(deadline)
            if msg.get("id") == rid and "error" in msg:
                raise RuntimeError(str(msg["error"]))
            p = msg.get("params", {})
            if p.get("threadId") not in (None, thread):
                continue
            if msg.get("method") == "item/agentMessage/delta":
                deltas.append(p.get("delta", ""))
            if msg.get("method") == "item/completed":
                item = p.get("item", {})
                if item.get("type") == "agentMessage":
                    texts.append(item.get("text", ""))
            if msg.get("method") == "turn/completed":
                turn = p.get("turn", {})
                if turn.get("status") != "completed":
                    raise RuntimeError("Codex turn 未完成：" + str(turn))
                return "\n".join(texts) or "".join(deltas)

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            stream.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
