"""Resumo semanal: últimos 7 dias comparados com os 7 anteriores."""
from __future__ import annotations

import re
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from .mensagem import FORCA, esporte_pt, hm, kcal, parse_dt, scored, secao_metas

DIAS_PT = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _media(v: list[float]) -> float | None:
    return sum(v) / len(v) if v else None


def _seta(atual, anterior, maior_melhor=True, unidade="", casas=0) -> str:
    if atual is None:
        return "sem dados"
    txt = f"{atual:.{casas}f}{unidade}"
    if anterior is None:
        return txt
    dif = atual - anterior
    if abs(dif) < 10 ** -casas / 2:
        return txt + " (igual à semana anterior)"
    bom = (dif > 0) == maior_melhor
    return txt + f" ({'+' if dif > 0 else ''}{dif:.{casas}f}{unidade} vs semana anterior {'✅' if bom else '⚠️'})"


def _periodo(dados: dict, ini: date, fim: date, tz) -> dict:
    no = lambda s: ini <= parse_dt(s, tz).date() <= fim  # noqa: E731
    recs = [r for r in scored(dados["recoveries"]) if no(r["created_at"])]
    sonos = [s for s in scored(dados["sleeps"]) if not s.get("nap") and no(s["end"])]
    treinos = [w for w in scored(dados["workouts"]) if no(w["start"])]
    dormido = [s["score"]["stage_summary"]["total_light_sleep_time_milli"]
               + s["score"]["stage_summary"]["total_slow_wave_sleep_time_milli"]
               + s["score"]["stage_summary"]["total_rem_sleep_time_milli"] for s in sonos]
    necessario = [sum(v for k, v in s["score"]["sleep_needed"].items() if k.endswith("_milli")) for s in sonos]
    corridas = [w for w in treinos if (w.get("sport_name") or "").lower() == "running"]
    return {
        "recs": recs,
        "rec": _media([r["score"]["recovery_score"] for r in recs]),
        "hrv": _media([r["score"]["hrv_rmssd_milli"] for r in recs if r["score"].get("hrv_rmssd_milli")]),
        "fcr": _media([r["score"]["resting_heart_rate"] for r in recs if r["score"].get("resting_heart_rate")]),
        "sono": _media(dormido),
        "deficit": sum(max(n - d, 0) for n, d in zip(necessario, dormido)),
        "treinos": treinos,
        "km": sum(w["score"].get("distance_meter") or 0 for w in corridas) / 1000,
        "corridas": corridas,
        "forca": [w for w in treinos if (w.get("sport_name") or "").lower() in FORCA],
        "kcal": sum(kcal(w["score"].get("kilojoule")) for w in treinos),
        "esforco": sum(w["score"]["strain"] for w in treinos),
    }


def montar_semana(dados: dict, cfg: dict, historico_peso: dict, hoje: date) -> str:
    tz = ZoneInfo(cfg.get("fuso_horario", "America/Sao_Paulo"))
    fim = hoje - timedelta(days=1)
    ini = fim - timedelta(days=6)
    a = _periodo(dados, ini, fim, tz)
    b = _periodo(dados, ini - timedelta(days=7), ini - timedelta(days=1), tz)
    nome = cfg.get("nome") or dados.get("profile", {}).get("first_name", "")

    linhas = [f"📊 Resumo da semana{', ' + nome if nome else ''} ({ini:%d/%m} a {fim:%d/%m})", ""]

    linhas += ["🔋 Recuperação",
               f"   Média: {_seta(a['rec'], b['rec'], unidade='%')}",
               f"   VFC média: {_seta(a['hrv'], b['hrv'], unidade=' ms')}",
               f"   FC de repouso: {_seta(a['fcr'], b['fcr'], maior_melhor=False, unidade=' bpm')}"]
    if a["recs"]:
        cores = [r["score"]["recovery_score"] for r in a["recs"]]
        verdes = sum(c >= 67 for c in cores)
        vermelhos = sum(c < 34 for c in cores)
        melhor = max(a["recs"], key=lambda r: r["score"]["recovery_score"])
        linhas.append(f"   {verdes} dia(s) verde(s), {len(cores) - verdes - vermelhos} amarelo(s), {vermelhos} vermelho(s). "
                      f"Melhor dia: {DIAS_PT[parse_dt(melhor['created_at'], tz).weekday()]} "
                      f"({melhor['score']['recovery_score']:.0f}%).")

    linhas += ["", "😴 Sono"]
    if a["sono"] is not None:
        sono_txt = hm(a["sono"]) + (f" ({'+' if a['sono'] >= b['sono'] else '-'}{hm(abs(a['sono'] - b['sono']))} vs semana anterior)"
                                    if b["sono"] is not None else "")
        linhas.append(f"   Média por noite: {sono_txt}")
        linhas.append(f"   Sono que faltou na semana (soma): {hm(a['deficit'])}"
                      + (" — é isso que mais trava a sua recuperação." if a["deficit"] > 3 * 3600000 else "."))

    linhas += ["", "🏋️ Treinos",
               f"   {len(a['treinos'])} treino(s): {len(a['corridas'])} corrida(s), {len(a['forca'])} de força, "
               f"{len(a['treinos']) - len(a['corridas']) - len(a['forca'])} outro(s).",
               f"   Corrida: {_seta(a['km'], b['km'], unidade=' km', casas=1)}",
               f"   Calorias em treino: {a['kcal']:.0f} kcal · esforço somado: {a['esforco']:.1f}"]
    if a["corridas"]:
        maior = max(a["corridas"], key=lambda w: w["score"].get("distance_meter") or 0)
        dia = parse_dt(maior["start"], tz).weekday()
        linhas.append(f"   Treino mais longo: {(maior['score'].get('distance_meter') or 0) / 1000:.1f} km "
                      f"{'no' if dia >= 5 else 'na'} {DIAS_PT[dia]}.")
    # Regra dos 10%: aumento de volume de corrida acima disso eleva o risco de lesão.
    if b["km"] and a["km"] > b["km"] * 1.1:
        linhas.append(f"   ⚠️ Volume de corrida subiu {(a['km'] / b['km'] - 1) * 100:.0f}%. Acima de ~10% por semana "
                      f"aumenta o risco de lesão; segure o volume na próxima semana.")

    pesos = sorted((d, p) for d, p in historico_peso.items() if ini.isoformat() <= d <= hoje.isoformat())
    if len(pesos) >= 2:
        dif = round((pesos[-1][1] - pesos[0][1]) * 1000)
        linhas += ["", f"⚖️ Peso: {pesos[0][1]:.1f} → {pesos[-1][1]:.1f} kg "
                       f"({'+' if dif > 0 else ''}{dif} g na semana)."]

    metas = secao_metas(dados, cfg, fim, tz)
    if metas:
        linhas += ["", metas]

    # Foco da próxima semana: o ponto mais fraco.
    linhas.append("")
    if a["deficit"] > 3 * 3600000:
        foco = "sono. Tente ir para a cama 30 min mais cedo em pelo menos 4 noites."
    elif a["rec"] is not None and a["rec"] < 50:
        foco = "recuperação. Inclua 1 dia a mais de descanso ou treino leve."
    elif b["km"] and a["km"] > b["km"] * 1.1:
        foco = "consolidar o volume de corrida, sem aumentar."
    elif not a["forca"]:
        foco = "voltar à musculação: 2 sessões protegem as articulações e melhoram o pace."
    else:
        foco = "manter a consistência. A semana foi equilibrada, siga o plano."
    linhas.append(f"🎯 Foco da próxima semana: {foco}")

    return re.sub(r"(\d)\.(\d)", r"\1,\2", "\n".join(linhas))


def secao_tendencia(dados: dict, cfg: dict, historico_peso: dict, hoje: date) -> str:
    """Versão diária e compacta: janela móvel dos últimos 7 dias vs os 7 anteriores."""
    tz = ZoneInfo(cfg.get("fuso_horario", "America/Sao_Paulo"))
    fim = hoje - timedelta(days=1)
    ini = fim - timedelta(days=6)
    a = _periodo(dados, ini, fim, tz)
    b = _periodo(dados, ini - timedelta(days=7), ini - timedelta(days=1), tz)
    if not a["recs"] and not a["treinos"]:
        return ""
    linhas = ["📈 Seus últimos 7 dias (vs os 7 anteriores):"]
    if a["rec"] is not None:
        linhas.append(f"   Recuperação média: {_seta(a['rec'], b['rec'], unidade='%')}")
    if a["hrv"] is not None:
        linhas.append(f"   VFC média: {_seta(a['hrv'], b['hrv'], unidade=' ms')}")
    if a["sono"] is not None:
        linhas.append(f"   Sono médio: {hm(a['sono'])} por noite · faltaram {hm(a['deficit'])} na soma da semana")
    linhas.append(f"   Corrida: {_seta(a['km'], b['km'], unidade=' km', casas=1)} · "
                  f"{len(a['forca'])} treino(s) de força")
    if b["km"] and a["km"] > b["km"] * 1.1:
        linhas.append(f"   ⚠️ Volume de corrida {(a['km'] / b['km'] - 1) * 100:.0f}% maior que na semana anterior: "
                      f"acima de ~10% aumenta o risco de lesão.")
    pesos = sorted((d, p) for d, p in historico_peso.items() if ini.isoformat() <= d <= hoje.isoformat())
    if len(pesos) >= 2:
        dif = round((pesos[-1][1] - pesos[0][1]) * 1000)
        linhas.append(f"   Peso em 7 dias: {'+' if dif > 0 else ''}{dif} g")

    if a["deficit"] > 3 * 3600000:
        foco = "sono. É o que mais está segurando a sua recuperação."
    elif a["rec"] is not None and a["rec"] < 50:
        foco = "recuperação. Encaixe um dia a mais de descanso ou treino leve."
    elif b["km"] and a["km"] > b["km"] * 1.1:
        foco = "segurar o volume de corrida nos próximos dias."
    elif not a["forca"]:
        foco = "voltar à musculação. Duas sessões por semana protegem as articulações e melhoram o pace."
    else:
        foco = "manter a consistência. A semana está equilibrada."
    linhas.append(f"   🎯 Foco da semana: {foco}")
    return re.sub(r"(\d)\.(\d)", r"\1,\2", "\n".join(linhas))
