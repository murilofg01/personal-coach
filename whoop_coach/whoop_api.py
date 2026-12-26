"""Cliente mínimo da API oficial da Whoop (v2), só com a biblioteca padrão.

Documentação: https://developer.whoop.com/api
"""
from __future__ import annotations

import fcntl
import json
import secrets
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

API = "https://api.prod.whoop.com/developer"
AUTH_URL = "https://api.prod.whoop.com/oauth/oauth2/auth"
TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
SCOPES = "offline read:recovery read:cycles read:workout read:sleep read:profile read:body_measurement"


class WhoopClient:
    def __init__(self, client_id: str, client_secret: str, redirect_uri: str, token_file: Path):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.token_file = token_file
        self.tokens = json.loads(token_file.read_text()) if token_file.exists() else None

    # ---------- OAuth ----------
    def login(self) -> None:
        """Abre o navegador para autorizar o app e salva os tokens (fazer uma vez só)."""
        state = secrets.token_urlsafe(16)
        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": SCOPES,
            "state": state,
        }
        url = AUTH_URL + "?" + urllib.parse.urlencode(params)
        result: dict = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                result.update({k: v[0] for k, v in q.items()})
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write("Pronto! Pode fechar esta aba.".encode())

            def log_message(self, *a):
                pass

        port = urllib.parse.urlparse(self.redirect_uri).port or 80
        print(f"Abrindo o navegador para autorizar a Whoop...\nSe não abrir, acesse:\n{url}\n")
        webbrowser.open(url)
        with HTTPServer(("localhost", port), Handler) as srv:
            while "code" not in result and "error" not in result:
                srv.handle_request()
        if result.get("state") != state:
            raise RuntimeError("State OAuth não confere; tente de novo.")
        if "error" in result:
            raise RuntimeError(f"Autorização negada: {result}")
        self._token_request({"grant_type": "authorization_code", "code": result["code"],
                             "redirect_uri": self.redirect_uri})
        print(f"Tokens salvos em {self.token_file}")

    def _token_request(self, data: dict) -> None:
        data |= {"client_id": self.client_id, "client_secret": self.client_secret}
        req = urllib.request.Request(TOKEN_URL, data=urllib.parse.urlencode(data).encode(),
                                     headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "whoop-coach/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            tok = json.loads(r.read())
        tok["expires_at"] = time.time() + tok.get("expires_in", 3600) - 60
        self.tokens = tok
        self.token_file.write_text(json.dumps(tok, indent=2))
        self.token_file.chmod(0o600)

    def _access_token(self) -> str:
        if not self.tokens:
            raise RuntimeError("Sem tokens. Rode primeiro:  python -m whoop_coach login")
        if time.time() >= self.tokens.get("expires_at", 0):
            # A Whoop gira o refresh token: o novo é salvo a cada renovação. A trava impede que dois
            # processos (mensagem diária e aviso pós-treino) renovem ao mesmo tempo e invalidem o acesso.
            with open(self.token_file.with_suffix(".lock"), "w") as trava:
                fcntl.flock(trava, fcntl.LOCK_EX)
                self.tokens = json.loads(self.token_file.read_text())
                if time.time() >= self.tokens.get("expires_at", 0):
                    self._token_request({"grant_type": "refresh_token", "scope": "offline",
                                         "refresh_token": self.tokens["refresh_token"]})
        return self.tokens["access_token"]

    # ---------- Leitura ----------
    def _get(self, path: str, params: dict | None = None) -> dict:
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._access_token()}", "User-Agent": "whoop-coach/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())

    def _collection(self, path: str, start: datetime, end: datetime | None = None) -> list[dict]:
        params = {"start": _iso(start), "limit": 25}
        if end:
            params["end"] = _iso(end)
        records: list[dict] = []
        while True:
            page = self._get(path, params)
            records += page.get("records", [])
            if not page.get("next_token"):
                return records
            params["nextToken"] = page["next_token"]

    def fetch_all(self, since: datetime, goal_since: datetime) -> dict:
        """Baixa tudo que a mensagem precisa."""
        return {
            "profile": self._get("/v2/user/profile/basic"),
            "body": self._get("/v2/user/measurement/body"),
            "recoveries": self._collection("/v2/recovery", since),
            "sleeps": self._collection("/v2/activity/sleep", since),
            "cycles": self._collection("/v2/cycle", since),
            "workouts": self._collection("/v2/activity/workout", min(since, goal_since)),
        }


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
