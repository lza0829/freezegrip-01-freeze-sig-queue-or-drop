"""夹具公共工具：起独立 API、拿独立库、断言读面。

夹具全部走真实 HTTP（与前端同一套接口），不直接 import 服务函数，
以免只改了提示文案却把入口接到错的地方而夹具仍绿。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"


def _encode_path(path: str) -> str:
    from urllib.parse import quote

    return quote(path, safe="/?=&%")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Api:
    def __init__(self, db_path: str, port: int | None = None, env: dict | None = None):
        self.db_path = db_path
        self.port = port or free_port()
        self.env = dict(os.environ)
        self.env["FREEZEGRIP_DB"] = db_path
        self.env.setdefault("PYTHONPATH", str(BACKEND))
        self.env.update(env or {})
        self.proc: subprocess.Popen | None = None

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}/api"

    def start(self, timeout: float = 20.0) -> "Api":
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--log-level",
                "warning",
            ],
            cwd=str(BACKEND),
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                self.get("/健康")
                return self
            except Exception:
                if self.proc.poll() is not None:
                    out = self.proc.stderr.read().decode("utf-8", "replace")
                    raise RuntimeError(f"API 启动失败:\n{out}")
                time.sleep(0.15)
        raise TimeoutError("API 未在时限内就绪")

    def kill(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc = None

    # --- HTTP ---
    def _req(self, method: str, path: str, body=None, timeout=30.0):
        url = self.base + _encode_path(path)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read().decode()
            try:
                payload = json.loads(raw)
            except Exception:
                payload = {"detail": raw}
            return e.code, payload

    def get(self, path: str, timeout=30.0):
        st, body = self._req("GET", path, timeout=timeout)
        if st >= 400:
            raise RuntimeError(f"GET {path} -> {st} {body}")
        return body

    def post(self, path: str, body=None, timeout=30.0):
        st, payload = self._req("POST", path, body if body is not None else {}, timeout=timeout)
        if st >= 400:
            raise RuntimeError(f"POST {path} -> {st} {payload}")
        return payload

    def put(self, path: str, body=None, timeout=30.0):
        st, payload = self._req("PUT", path, body if body is not None else {}, timeout=timeout)
        if st >= 400:
            raise RuntimeError(f"PUT {path} -> {st} {payload}")
        return payload

    # --- 面向出题的动作 ---
    def freeze(self, gid: str, reason: str = "夹具挂起") -> dict:
        return self.post(f"/组/{gid}/挂起", {"reason": reason})

    def thaw(self, gid: str) -> dict:
        return self.post(f"/组/{gid}/解冻", {})

    def inject(self, gid: str, tid: str, sig: str = "TERM") -> dict:
        return self.post(f"/组/{gid}/信号", {"task_id": tid, "sig": sig})

    def set_fate(self, fate: str) -> dict:
        pol = self.get("/策略")
        pol["signal_fate"] = fate
        return self.put(
            "/策略",
            {
                "signal_fate": pol["signal_fate"],
                "write_fate": pol["write_fate"],
                "half_freeze_rollback": bool(pol["half_freeze_rollback"]),
                "cross_group_block": bool(pol["cross_group_block"]),
            },
        )

    def ledger(self, gid: str | None = None):
        return self.get(f"/积压簿?group_id={gid}" if gid else "/积压簿")

    def sink(self, gid: str | None = None):
        return self.get(f"/沉没井?group_id={gid}" if gid else "/沉没井")

    def signals(self, gid: str | None = None):
        return self.get(f"/信号?group_id={gid}" if gid else "/信号")

    def verify(self):
        return self.get("/合缝")


class TempDb:
    def __enter__(self) -> str:
        fd, path = tempfile.mkstemp(prefix="fz-fixture-", suffix=".db")
        os.close(fd)
        os.unlink(path)  # 让 seed 自己建
        self.path = path
        return path

    def __exit__(self, *exc) -> None:
        for p in (self.path, self.path + "-wal", self.path + "-shm"):
            try:
                os.unlink(p)
            except FileNotFoundError:
                pass


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def snapshot_group(api: Api, gid: str) -> dict:
    """甲/乙各自的冻态与积压簿抄本，用于核对签面不串组。"""
    fs = {r["group_id"]: r for r in api.get("/冻态")}
    return {
        "frozen": bool(fs[gid]["frozen"]),
        "ledger": api.ledger(gid),
        "sink": api.sink(gid),
    }
