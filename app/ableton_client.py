"""Cliente UDP que habla con el Remote Script BeatSync dentro de Ableton Live."""
from __future__ import annotations

import json
import os
import socket
import tempfile
import time


class AbletonNotRunning(Exception):
    pass


class AbletonClient:
    def __init__(self, host="127.0.0.1", port=9876, timeout=15.0):
        self.host, self.port, self.timeout = host, port, timeout

    def _send(self, payload: dict, timeout: float | None = None, use_file=False) -> dict:
        out_file = None
        if use_file:
            fd, out_file = tempfile.mkstemp(prefix="beatsync_", suffix=".json")
            os.close(fd)
            os.remove(out_file)
            payload = dict(payload, out_file=out_file)

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(timeout or self.timeout)
        try:
            sock.sendto(json.dumps(payload).encode("utf-8"), (self.host, self.port))
            data, _ = sock.recvfrom(65535)
        except (socket.timeout, ConnectionResetError):
            raise AbletonNotRunning(
                "Ableton no responde. Verificá que Live esté abierto y que 'BeatSync' esté "
                "elegido como Control Surface en Preferencias > Link, Tempo & MIDI.")
        finally:
            sock.close()

        reply = json.loads(data.decode("utf-8"))
        if out_file and reply.get("out_file"):
            for _ in range(20):
                if os.path.exists(out_file):
                    break
                time.sleep(0.05)
            with open(out_file, encoding="utf-8") as f:
                reply = json.load(f)
            os.remove(out_file)
        return reply

    def ping(self) -> dict:
        return self._send({"cmd": "ping"}, timeout=2.0)

    def dump(self, track: str | None = None) -> dict:
        return self._send({"cmd": "dump", "track": track or ""}, use_file=True)

    def check(self, payload: dict) -> dict:
        return self._send(dict(payload, cmd="check"), use_file=True)

    def setup(self, payload: dict) -> dict:
        return self._send(dict(payload, cmd="setup"), use_file=True)

    def apply(self, payload: dict) -> dict:
        return self._send(dict(payload, cmd="apply"), use_file=True)
