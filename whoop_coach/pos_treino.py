"""Aviso no Telegram logo depois de cada treino (corrida, futebol, musculação).

Rodado a cada poucos minutos. Se o treino foi gravado no Garmin, o aviso sai assim que ele
aparece no Garmin Connect, sem esperar a Whoop (strain e zonas entram no resumo da manhã).
Sem Garmin, sai assim que a Whoop termina de calcular a atividade. Cada treino gera um aviso só:
o horário de cada treino avisado fica guardado, e outra gravação do mesmo horário é ignorada.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .corrida_real import _dur, _kmh, _pace, secao_corrida_real
from .plano import treino_do_dia

CORRIDA_WHOOP = {"running", "treadmill running", "track & field", "trail running"}
MUSCULACAO_WHOOP = {"weightlifting", "powerlifting", "functional fitness", "strength trainer", "weightlifting msk",
                    "f45 training", "hiit", "crossfit"}
FUTEBOL_WHOOP = {"soccer", "futsal"}
ESPERA_GARMIN_MIN = 10   # corrida que só a Whoop viu espera um pouco o Garmin sincronizar (traz distância e pace)


def _utc(s: str) -> datetime:
    s = s.replace("Z", "+00:00").replace(" ", "T")
    d = datetime.fromisoformat(s[:19] + (s[19:] if "+" in s[19:] else ""))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _tipo_whoop(w: dict) -> str | None:
    nome = (w.get("sport_name") or "").replace("_", " ").lower()
    if nome in CORRIDA_WHOOP:
        return "corrida"
    if nome in FUTEBOL_WHOOP:
        return "futebol"
    if nome in MUSCULACAO_WHOOP:
        return "musculação"
    if w.get("sport_id") == -1 or nome == "activity":
        return None  # atividade genérica detectada sozinha: costuma ser ruído
    return nome or None


def _tipo_garmin(a: dict) -> str | None:
    t = (a.get("sport_type") or "").lower()
    if "run" in t:
        return "corrida"
    if "soccer" in t or "football" in t:
        return "futebol"
    if "strength" in t or t in {"fitness_equipment", "indoor_cardio", "hiit"}:
        return "musculação"
    return t.replace("_", " ") or None


def _sobrepoe(a0, a1, b0, b1) -> bool:
    inter = (min(a1, b1) - max(a0, b0)).total_seconds()
    menor = min((a1 - a0).total_seconds(), (b1 - b0).total_seconds()) or 1
    return inter / menor >= 0.5


def _kcal(whoop: dict | None, garmin: dict | None) -> float | None:
    if whoop and (whoop.get("score") or {}).get("kilojoule"):
        return whoop["score"]["kilojoule"] / 4.184
    if garmin and garmin.get("calories"):
        return garmin["calories"]
    return None


def _zonas(whoop: dict | None) -> str:
    z = ((whoop or {}).get("score") or {}).get("zone_durations") or {}
    if not z:
        return ""
    m = lambda *ks: round(sum(z.get(f"zone_{k}_milli") or 0 for k in ks) / 60000)
    return f"Zonas de FC: leve (Z1–2) {m('one', 'two')} min · moderada (Z3) {m('three')} min · forte (Z4–5) {m('four', 'five')} min."


def _amanha(dia: date) -> str:
    t = treino_do_dia(dia + timedelta(days=1)) or {}
    partes = []
    if t.get("corrida"):
        partes.append(t["corrida"].split(" a ")[0])
    if t.get("academia"):
        partes.append(f"academia {t['academia']}")
    if t.get("futebol"):
        partes.append(t["futebol"])
    return "; ".join(partes) if partes else (t.get("nota") or "descanso")


def montar(tipo: str, inicio: datetime, garmin: dict | None, whoop: dict | None, tz) -> str:
    dia = inicio.astimezone(tz).date()
    plano = treino_do_dia(dia) or {}
    s = (whoop or {}).get("score") or {}
    dur_s = (garmin or {}).get("elapsed_time") or (garmin or {}).get("moving_time") or (
        (_utc(whoop["end"]) - _utc(whoop["start"])).total_seconds() if whoop else 0)
    kcal = _kcal(whoop, garmin)
    fc_med = (garmin or {}).get("average_heartrate") or s.get("average_heart_rate")
    fc_max = (garmin or {}).get("max_heartrate") or s.get("max_heart_rate")

    stats = [f"⏱ {_dur(dur_s)}"]
    if kcal:
        stats.append(f"🔥 {kcal:.0f} kcal")
    if s.get("strain"):
        stats.append(f"Strain {s['strain']:.1f}")
    if fc_med:
        stats.append(f"❤️ FC média {fc_med:.0f}" + (f" (máx {fc_max:.0f})" if fc_max else ""))
    linhas = []

    if tipo == "corrida":
        km = ((garmin or {}).get("distance") or s.get("distance_meter") or 0) / 1000
        v = _kmh((garmin or {}).get("average_speed") or 0) or (km / (dur_s / 3600) if km and dur_s else 0)
        alvo = plano.get("corrida", "").split(" a ")[0] if plano.get("corrida") else ""
        linhas.append("🏃 Treino de corrida concluído!" + (f" Plano de hoje: {alvo}." if alvo else ""))
        if km:
            linhas.append(f"📏 {km:.2f} km · média {v:.1f} km/h ({_pace(v)})")
        linhas.append(" · ".join(stats))
        if garmin:
            analise = secao_corrida_real([garmin], plano, dia).splitlines()[2:]
            analise = [a.strip() for a in analise]
            acima = any("acima da zona" in a for a in analise)
            faltou = any("a menos" in a for a in analise)
            if not plano.get("corrida"):
                linhas.append("Corrida extra, fora do plano de hoje. Ótimo, só cuide para não roubar energia do próximo treino.")
            elif acima and not faltou:
                linhas.append("O pace ficou acima do esperado, mas isso não é problema. Nas leves, segurar o ritmo "
                              "constrói mais resistência e deixa as pernas inteiras para o longão e os tiros.")
            elif faltou:
                linhas.append("Ficou um pouco abaixo da distância planejada, mas tudo bem: constância vale mais que um treino perfeito.")
            else:
                linhas.append("Treino cumprido como planejado 👏")
            linhas += analise
        elif plano.get("corrida"):
            linhas.append("Registrado só pela Whoop (sem distância do relógio).")
        if garmin and not whoop:
            linhas.append("Strain e zonas de FC da Whoop entram no resumo de amanhã cedo.")
        z = _zonas(whoop)
        if z:
            linhas.append(z)
        if km >= 12 or s.get("strain", 0) >= 14:
            linhas.append("💧 Treino longo: hidrate e coma carboidrato + proteína nas próximas 2 h.")

    elif tipo == "futebol":
        linhas.append("⚽ Futebol concluído!")
        linhas.append(" · ".join(stats))
        z = _zonas(whoop)
        if z:
            linhas.append(z)
        st = s.get("strain", 0)
        if st >= 15:
            linhas.append("Jogo bem intenso. Hidrate, coma bem e durma cedo para a recuperação de amanhã.")
        elif st:
            linhas.append("Carga moderada, boa para manter o condicionamento sem atrapalhar os treinos de corrida.")

    elif tipo == "musculação":
        grupo = plano.get("academia")
        linhas.append("🏋️ Musculação concluída!" + (f" Plano de hoje: {grupo}." if grupo else ""))
        linhas.append(" · ".join(stats))
        linhas.append("Força nas pernas e no tronco protege joelhos e quadril e deixa a passada mais econômica na meia. "
                      "Proteína nas próximas horas ajuda a recuperar.")
    else:
        linhas.append(f"✅ Treino concluído: {tipo}.")
        linhas.append(" · ".join(stats))

    linhas.append(f"📅 Amanhã: {_amanha(dia)}.")
    return re.sub(r"(\d)\.(\d)", r"\1,\2", "\n".join(linhas))


# ---------- busca e controle do que já foi avisado ----------
def _garmin(raiz: Path, dias: list[date]) -> list[dict] | None:
    py = Path(os.environ.get("GARMIN_PYTHON") or raiz / ".venv" / "bin" / "python")
    tokens = raiz / "dados" / "garmin_tokens"
    if not py.exists() or not (tokens.exists() and any(tokens.iterdir())):
        return None
    saida = []
    for d in dias:
        r = subprocess.run([str(py), "-I", str(raiz / "whoop_coach" / "garmin_busca.py"), "atividades", d.isoformat()],
                           capture_output=True, text=True, timeout=180)
        if r.returncode != 0:
            raise RuntimeError(f"Garmin: {(r.stderr or r.stdout).strip().splitlines()[-1:]}")
        saida += json.loads(r.stdout)
    return saida


def rodar(cliente_whoop, raiz: Path, tz, enviar, agora: datetime | None = None) -> list[str]:
    estado_p = raiz / "dados" / "pos_treino.json"
    agora = agora or datetime.now(timezone.utc)
    if not estado_p.exists():  # primeira vez: só avisa treinos que terminarem daqui pra frente
        estado_p.write_text(json.dumps({"desde": agora.isoformat(), "enviados": {}}, indent=2))
        return []
    estado = json.loads(estado_p.read_text())
    desde = _utc(estado["desde"])
    env = estado["enviados"]
    janelas = estado.setdefault("janelas", [])  # [início, fim] de cada treino já avisado

    local = agora.astimezone(tz)
    hoje = local.date()
    dias = ([hoje - timedelta(days=1)] if local.hour < 3 else []) + [hoje]  # de madrugada, confere o fim de ontem
    try:
        garmin = _garmin(raiz, dias)
    except Exception as e:
        print(f"Aviso: {e}")
        garmin = []  # sem Garmin agora: tenta de novo na próxima rodada
    tem_garmin = garmin is not None
    garmin = garmin or []
    whoop = [w for w in cliente_whoop._collection("/v2/activity/workout", agora - timedelta(hours=36))
             if w.get("score_state") == "SCORED"]

    eventos, usados = [], set()
    for a in garmin:
        ini = _utc(a["start_gmt"])
        fim = ini + timedelta(seconds=a.get("elapsed_time") or a.get("moving_time") or 0)
        par = next((w for w in whoop if _sobrepoe(ini, fim, _utc(w["start"]), _utc(w["end"]))), None)
        if par:
            usados.add(par["id"])
        eventos.append({"id": f"g{a['activityId']}", "outro": par and f"w{par['id']}", "fim": fim, "ini": ini,
                        "tipo": _tipo_garmin(a) if not par or _tipo_garmin(a) == "corrida" else (_tipo_whoop(par) or _tipo_garmin(a)),
                        "garmin": a, "whoop": par})
    for w in whoop:
        if w["id"] in usados:
            continue
        eventos.append({"id": f"w{w['id']}", "outro": None, "ini": _utc(w["start"]), "fim": _utc(w["end"]),
                        "tipo": _tipo_whoop(w), "garmin": None, "whoop": w})

    enviadas = []
    for e in sorted(eventos, key=lambda e: e["fim"]):
        if e["fim"] <= desde or not e["tipo"] or e["id"] in env or (e["outro"] and e["outro"] in env):
            continue
        if any(_sobrepoe(e["ini"], e["fim"], _utc(a), _utc(b)) for a, b in janelas):
            env[e["id"]] = agora.isoformat()  # mesmo treino, gravado pelo outro aparelho: já foi avisado
            continue
        min_desde_fim = (agora - e["fim"]).total_seconds() / 60
        if e["tipo"] == "corrida" and not e["garmin"] and tem_garmin and min_desde_fim < ESPERA_GARMIN_MIN:
            continue
        texto = montar(e["tipo"], e["ini"], e["garmin"], e["whoop"], tz)
        enviar(texto)
        enviadas.append(texto)
        env[e["id"]] = agora.isoformat()
        janelas.append([e["ini"].isoformat(), e["fim"].isoformat()])
        if e["outro"]:
            env[e["outro"]] = agora.isoformat()
        estado_p.write_text(json.dumps(estado, indent=2))
    # esquece ids com mais de 10 dias
    limite = (agora - timedelta(days=10)).isoformat()
    estado["enviados"] = {k: v for k, v in env.items() if v >= limite}
    estado["janelas"] = [j for j in janelas if j[1] >= limite]
    estado_p.write_text(json.dumps(estado, indent=2))
    return enviadas
