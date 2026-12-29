"""Lê as corridas do Garmin Connect (acesso não oficial, biblioteca garminconnect).

Roda no Python 3.12 da pasta .venv, separado do programa principal:
  .venv/bin/python whoop_coach/garmin_busca.py login              # primeiro acesso (pode pedir código de verificação)
  .venv/bin/python whoop_coach/garmin_busca.py corridas 2026-12-26 # imprime JSON com as corridas do dia
O e-mail e a senha ficam no arquivo .env (GARMIN_EMAIL / GARMIN_SENHA); depois do primeiro
login, o acesso é renovado com os tokens salvos em dados/garmin_tokens.
"""
import fcntl
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TOKENS = RAIZ / "dados" / "garmin_tokens"
CORRIDAS = {"running", "treadmill_running", "trail_running", "track_running", "street_running",
            "indoor_running", "virtual_run"}


def ler_env() -> None:
    arq = RAIZ / ".env"
    if arq.exists():
        for linha in arq.read_text(encoding="utf-8").splitlines():
            if "=" in linha and not linha.lstrip().startswith("#"):
                k, v = linha.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def conectar(interativo: bool):
    from garminconnect import Garmin
    ler_env()
    TOKENS.mkdir(parents=True, exist_ok=True)
    os.chmod(TOKENS, 0o700)
    email, senha = os.environ.get("GARMIN_EMAIL") or None, os.environ.get("GARMIN_SENHA") or None
    tem_tokens = any(TOKENS.iterdir())
    if not tem_tokens and not (email and senha):
        raise SystemExit("Preencha GARMIN_EMAIL e GARMIN_SENHA no arquivo .env.")
    g = Garmin(email, senha,
               prompt_mfa=(lambda: input("Código de verificação que a Garmin mandou: ").strip()) if interativo else None,
               return_on_mfa=not interativo)
    status, _ = g.login(str(TOKENS))
    if status == "needs_mfa":
        raise SystemExit("PRECISA_CODIGO")
    with_dump = getattr(g, "client", None)
    if with_dump is not None:
        try:
            with_dump.dump(str(TOKENS))
        except Exception:
            pass
    for p in TOKENS.iterdir():
        os.chmod(p, 0o600)
    return g


def _trava():
    """Só um processo por vez mexe nos tokens do Garmin."""
    (RAIZ / "dados").mkdir(exist_ok=True)
    f = open(RAIZ / "dados" / "garmin.lock", "w")
    fcntl.flock(f, fcntl.LOCK_EX)
    return f


def _voltas(g, aid) -> list:
    try:
        return [{"distance": v.get("distance"), "moving_time": v.get("movingDuration") or v.get("duration"),
                 "average_speed": v.get("averageMovingSpeed") or v.get("averageSpeed"),
                 "average_heartrate": v.get("averageHR")}
                for v in (g.get_activity_splits(aid) or {}).get("lapDTOs", [])]
    except Exception:
        return []


def atividades(dia: str) -> list:
    """Todas as atividades do dia (qualquer esporte), com calorias; voltas só nas corridas."""
    g = conectar(interativo=False)
    saida = []
    for a in g.get_activities_by_date(dia, dia):
        tipo = (a.get("activityType") or {}).get("typeKey", "")
        saida.append({
            "activityId": a.get("activityId"), "name": a.get("activityName"), "sport_type": tipo,
            "start_gmt": a.get("startTimeGMT"), "start_date_local": a.get("startTimeLocal"),
            "distance": a.get("distance"), "moving_time": a.get("movingDuration") or a.get("duration"),
            "elapsed_time": a.get("elapsedDuration") or a.get("duration"),
            "average_speed": a.get("averageMovingSpeed") or a.get("averageSpeed"), "max_speed": a.get("maxSpeed"),
            "average_heartrate": a.get("averageHR"), "max_heartrate": a.get("maxHR"),
            "total_elevation_gain": a.get("elevationGain"), "calories": a.get("calories"),
            "voltas": _voltas(g, a["activityId"]) if "run" in tipo else [],
        })
    return saida


def corridas(dia: str) -> list:
    g = conectar(interativo=False)
    saida = []
    for a in g.get_activities_by_date(dia, dia):
        tipo = (a.get("activityType") or {}).get("typeKey", "")
        if tipo not in CORRIDAS and "run" not in tipo:
            continue
        voltas = []
        try:
            for v in (g.get_activity_splits(a["activityId"]) or {}).get("lapDTOs", []):
                voltas.append({"distance": v.get("distance"), "moving_time": v.get("movingDuration") or v.get("duration"),
                               "average_speed": v.get("averageMovingSpeed") or v.get("averageSpeed"),
                               "average_heartrate": v.get("averageHR")})
        except Exception:
            pass
        saida.append({
            "name": a.get("activityName"), "sport_type": tipo, "start_date_local": a.get("startTimeLocal"),
            "start_gmt": a.get("startTimeGMT"), "calories": a.get("calories"),
            "distance": a.get("distance"), "moving_time": a.get("movingDuration") or a.get("duration"),
            "elapsed_time": a.get("elapsedDuration") or a.get("duration"),
            "average_speed": a.get("averageMovingSpeed") or a.get("averageSpeed"), "max_speed": a.get("maxSpeed"),
            "average_heartrate": a.get("averageHR"), "max_heartrate": a.get("maxHR"),
            "total_elevation_gain": a.get("elevationGain"), "voltas": voltas,
        })
    return saida


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    trava = _trava()
    if cmd == "login":
        conectar(interativo=sys.stdin.isatty())
        print("Garmin conectado! Acesso salvo.")
    elif cmd == "corridas" and len(sys.argv) == 3:
        print(json.dumps(corridas(sys.argv[2])))
    elif cmd == "atividades" and len(sys.argv) == 3:
        print(json.dumps(atividades(sys.argv[2])))
    else:
        raise SystemExit(__doc__)
