"""Cliente mínimo da API oficial do Strava (v3), só com a biblioteca padrão.

As corridas do Garmin chegam aqui porque o Garmin Connect sincroniza com o Strava.
Documentação: https://developers.strava.com/docs/reference/
"""
from __future__ import annotations

import json
import secrets
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

API = "https://www.strava.com/api/v3"
AUTH_URL = "https://www.strava.com/oauth/authorize"
TOKEN_URL = "https://www.strava.com/oauth/token"
SCOPES = "read,activity:read_all"
UA = {"User-Agent": "whoop-coach/1.0"}
CORRIDAS = {"Run", "TrailRun", "VirtualRun"}


class StravaClient:
    def __init__(self, client_id: str, client_secret: str, redirect_uri: str, token_file: Path):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.token_file = token_file
        self.tokens = json.loads(token_file.read_text()) if token_file.exists() else None

    def login(self) -> None:
        """Abre o navegador para autorizar o Strava e salva os tokens (fazer uma vez só)."""
        state = secrets.token_urlsafe(16)
        url = AUTH_URL + "?" + urllib.parse.urlencode({
            "client_id": self.client_id, "redirect_uri": self.redirect_uri, "response_type": "code",
            "approval_prompt": "auto", "scope": SCOPES, "state": state,
        })
        result: dict = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                result.update({k: v[0] for k, v in q.items()})
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write("Pronto! Strava autorizado. Pode fechar esta aba.".encode())

            def log_message(self, *a):
                pass

        port = urllib.parse.urlparse(self.redirect_uri).port or 80
        print(f"Abrindo o navegador para autorizar o Strava...\nSe não abrir, acesse:\n{url}\n", flush=True)
        webbrowser.open(url)
        with HTTPServer(("localhost", port), Handler) as srv:
            while "code" not in result and "error" not in result:
                srv.handle_request()
        if result.get("state") != state:
            raise RuntimeError("State OAuth não confere; tente de novo.")
        if "error" in result:
            raise RuntimeError(f"Autorização negada: {result}")
        if "activity:read" not in result.get("scope", ""):
            raise RuntimeError("Marque a permissão de ver suas atividades na tela do Strava e tente de novo.")
        self._token_request({"grant_type": "authorization_code", "code": result["code"]})
        print(f"Tokens do Strava salvos em {self.token_file}")

    def _token_request(self, data: dict) -> None:
        data = {**data, "client_id": self.client_id, "client_secret": self.client_secret}
        req = urllib.request.Request(TOKEN_URL, data=urllib.parse.urlencode(data).encode(), headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            tok = json.loads(r.read())
        tok.pop("athlete", None)  # não precisamos guardar o perfil
        self.tokens = tok
        self.token_file.write_text(json.dumps(tok, indent=2))
        self.token_file.chmod(0o600)

    def _access_token(self) -> str:
        if not self.tokens:
            raise RuntimeError("Sem tokens do Strava. Rode primeiro:  python -m whoop_coach strava-login")
        if time.time() >= self.tokens.get("expires_at", 0) - 120:
            self._token_request({"grant_type": "refresh_token", "refresh_token": self.tokens["refresh_token"]})
        return self.tokens["access_token"]

    def _get(self, path: str, params: dict | None = None):
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers={**UA, "Authorization": f"Bearer {self._access_token()}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())

    def corridas(self, inicio: datetime, fim: datetime) -> list[dict]:
        """Corridas entre as duas datas, cada uma com as voltas (laps) do relógio."""
        ativs = self._get("/athlete/activities", {"after": int(inicio.timestamp()),
                                                  "before": int(fim.timestamp()), "per_page": 30})
        saida = []
        for a in ativs:
            if (a.get("sport_type") or a.get("type")) not in CORRIDAS:
                continue
            a["voltas"] = [{k: v.get(k) for k in ("distance", "moving_time", "average_speed", "average_heartrate")}
                           for v in self._get(f"/activities/{a['id']}/laps")]
            saida.append({k: a.get(k) for k in (
                "id", "name", "sport_type", "start_date_local", "distance", "moving_time", "elapsed_time",
                "average_speed", "max_speed", "average_heartrate", "max_heartrate", "total_elevation_gain",
                "voltas")})
        return saida
