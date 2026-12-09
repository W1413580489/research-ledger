"""Authenticated Streamable HTTP MCP client with streaming >20MB binary evidence push."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .errors import AuthenticationError, EvidenceSecurityError, LedgerError, PermissionDeniedError
from .hashing import file_sha256


def _base_http_prefix(remote_url: str) -> str:
    """Strip trailing `/mcp` from an MCP endpoint URL to derive the server root prefix."""
    clean = remote_url.rstrip("/")
    if clean.endswith("/mcp"):
        return clean[:-4]
    return clean


class RemoteMCPClient:
    """Streamable HTTP (2025-03-26) client for cross-machine reconcile, reads, and >20MB streaming pushes."""

    def __init__(
        self,
        remote_url: str,
        *,
        bearer_token: str,
        timeout: float = 60.0,
    ) -> None:
        if not bearer_token or not bearer_token.strip():
            raise AuthenticationError("远程 MCP 请求必须提供有效 Bearer Token")
        self.remote_url = remote_url
        self.base_url = _base_http_prefix(remote_url)
        self.bearer_token = bearer_token.strip()
        self.timeout = timeout
        self.session_id: str | None = None
        self._rpc_id = 1

    def __enter__(self) -> RemoteMCPClient:
        self.initialize()
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        try:
            self.close()
        except Exception:
            pass

    def _post_jsonrpc(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.bearer_token}",
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        req = urllib.request.Request(
            self.remote_url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                new_sid = resp.headers.get("Mcp-Session-Id")
                if new_sid:
                    self.session_id = new_sid
                raw = resp.read().decode("utf-8").strip()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 401:
                raise AuthenticationError(f"远程认证失败 (HTTP 401): {body}") from exc
            if exc.code == 403:
                raise PermissionDeniedError(f"远程权限不足 (HTTP 403): {body}") from exc
            raise LedgerError(f"远程 MCP 请求失败 (HTTP {exc.code}): {body}") from exc

    def initialize(self) -> str:
        resp = self._post_jsonrpc(
            {"jsonrpc": "2.0", "id": self._rpc_id, "method": "initialize", "params": {}}
        )
        self._rpc_id += 1
        if not resp or "error" in resp:
            raise LedgerError(f"远程 MCP 初始化失败：{resp}")
        self._post_jsonrpc({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        return self.session_id or ""

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.session_id:
            self.initialize()
        resp = self._post_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": self._rpc_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            }
        )
        self._rpc_id += 1
        if not resp:
            raise LedgerError(f"远程工具 {name} 未返回响应")
        if "error" in resp:
            err = resp["error"]
            code = err.get("code")
            msg = str(err.get("message", err))
            if code == -32001:
                raise AuthenticationError(msg)
            if code == -32003:
                raise PermissionDeniedError(msg)
            raise LedgerError(msg)
        return dict(resp.get("result", {}).get("structuredContent", {}))

    def push_evidence_file(
        self,
        *,
        evidence_id: str,
        source_path: Path,
        chunk_size: int = 512 * 1024,
    ) -> dict[str, Any]:
        """Stream an arbitrary-size local file (including >20MB) via HTTP PUT to the central server."""
        src = Path(source_path).resolve()
        if not src.exists() or not src.is_file():
            raise LedgerError(f"待补传的本地证据文件不存在：{source_path}")

        clean_id = evidence_id[len("ev://") :] if evidence_id.startswith("ev://") else evidence_id
        actual_sha = file_sha256(src)
        size_bytes = src.stat().st_size

        upload_url = f"{self.base_url}/evidence/{urllib.parse.quote(clean_id, safe='')}/upload"
        parsed = urllib.parse.urlsplit(upload_url)
        conn_cls = (
            http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        )
        path_with_query = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        conn = conn_cls(parsed.hostname or "127.0.0.1", parsed.port, timeout=self.timeout)
        try:
            conn.putrequest("PUT", path_with_query)
            conn.putheader("Authorization", f"Bearer {self.bearer_token}")
            conn.putheader("Content-Type", "application/octet-stream")
            conn.putheader("Content-Length", str(size_bytes))
            conn.putheader("X-Evidence-Sha256", actual_sha)
            conn.putheader("Expect", "100-continue")
            conn.endheaders()

            # Wait for 100 Continue (or early 401/403/404/422 rejection) before streaming >20MB body
            fp = conn.sock.makefile("rb")
            try:
                status_line = fp.readline().decode("iso-8859-1").strip()
                parts = status_line.split(" ", 2)
                pre_status = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 500
                pre_headers: dict[str, str] = {}
                while True:
                    hline = fp.readline().decode("iso-8859-1")
                    if hline in ("", "\r\n", "\n"):
                        break
                    if ":" in hline:
                        hk, hv = hline.split(":", 1)
                        pre_headers[hk.strip().lower()] = hv.strip()

                if pre_status != 100:
                    body_len = int(pre_headers.get("content-length", "0"))
                    raw_body = fp.read(body_len).decode("utf-8", errors="replace").strip() if body_len > 0 else ""
                    data = json.loads(raw_body) if raw_body.startswith("{") else {"raw": raw_body}
                    if pre_status == 401:
                        raise AuthenticationError(f"远程补传认证失败 (HTTP 401): {data}")
                    if pre_status == 403:
                        raise PermissionDeniedError(f"远程补传权限不足 (HTTP 403): {data}")
                    if pre_status == 422:
                        raise EvidenceSecurityError(str(data.get("error", {}).get("message", data)))
                    if pre_status >= 400:
                        raise LedgerError(f"远程补传失败 (HTTP {pre_status}): {data}")
                    return data
            finally:
                fp.close()

            with src.open("rb") as fh:
                while chunk := fh.read(chunk_size):
                    conn.send(chunk)

            resp = conn.getresponse()
            raw_body = resp.read().decode("utf-8", errors="replace").strip()
            data = json.loads(raw_body) if raw_body.startswith("{") else {"raw": raw_body}
            if resp.status == 401:
                raise AuthenticationError(f"远程补传认证失败 (HTTP 401): {data}")
            if resp.status == 403:
                raise PermissionDeniedError(f"远程补传权限不足 (HTTP 403): {data}")
            if resp.status == 422:
                raise EvidenceSecurityError(str(data.get("error", {}).get("message", data)))
            if resp.status >= 400:
                raise LedgerError(f"远程补传失败 (HTTP {resp.status}): {data}")
            return data
        finally:
            conn.close()

    def close(self) -> None:
        if not self.session_id:
            return
        req = urllib.request.Request(
            self.remote_url,
            headers={
                "Authorization": f"Bearer {self.bearer_token}",
                "Mcp-Session-Id": self.session_id,
            },
            method="DELETE",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout):
                pass
        finally:
            self.session_id = None
