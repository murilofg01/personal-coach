"""Compara a corrida de ontem (Garmin → Strava) com o que o plano pedia."""
from __future__ import annotations

import re
from datetime import date

from .plano import semana_do_plano, zonas


def _kmh(ms: float) -> float:
    return ms * 3.6


def _pace(kmh: float) -> str:
    seg = round(3600 / kmh) if kmh else 0
    return f"{seg // 60}:{seg % 60:02d}/km"


def _dur(seg: float) -> str:
    m = round(seg / 60)
    return f"{m // 60}h{m % 60:02d}" if m >= 60 else f"{m} min"


def _km_planejado(texto: str) -> float | None:
    m = re.search(r"(\d+(?:[.,]\d+)?) km no total", texto) or re.search(r"de (\d+(?:[.,]\d+)?) km", texto)
    return float(m.group(1).replace(",", ".")) if m else None


def secao_corrida_real(corridas: list[dict], plano_ontem: dict, ontem: date) -> str:
    if not corridas:
        if plano_ontem.get("corrida"):
            return ("⌚ Garmin: nenhuma corrida registrada ontem. Se você correu, confira se o relógio "
                    "sincronizou com o app Garmin Connect.")
        return ""
    semana = semana_do_plano(ontem)
    z = zonas(semana) if semana else None
    linhas = ["⌚ Corrida de ontem pelo Garmin:"]
    for c in corridas:
        km = (c.get("distance") or 0) / 1000
        v = _kmh(c.get("average_speed") or 0)
        txt = f"   • {km:.2f} km em {_dur(c.get('moving_time') or 0)}, média {v:.1f} km/h ({_pace(v)})"
        if c.get("average_heartrate"):
            txt += f", FC média {c['average_heartrate']:.0f} bpm"
        if c.get("total_elevation_gain"):
            txt += f", {c['total_elevation_gain']:.0f} m de subida"
        linhas.append(txt + ".")

    if not (z and plano_ontem.get("corrida")):
        return "\n".join(linhas)

    plano_txt = plano_ontem["corrida"]
    km_feito = sum((c.get("distance") or 0) for c in corridas) / 1000
    km_plan = _km_planejado(plano_txt)
    if km_plan:
        dif = km_feito - km_plan
        linhas.append(f"   Distância: {km_feito:.1f} de {km_plan:g} km planejados "
                      + ("✅" if abs(dif) <= max(0.5, km_plan * 0.08) else
                         f"({dif:+.1f} km {'a mais' if dif > 0 else 'a menos'})") + ".")

    leve = z["leve"]
    if plano_ontem.get("corrida_detalhe") and "qualidade" in plano_txt:
        # Treino de qualidade: procura as voltas rápidas (tiros/blocos) no relógio.
        zona = next((n for n in ("forte", "RP", "moderado") if re.search(rf"\b{n}\b", " ".join(plano_ontem["corrida_detalhe"]))), "forte")
        lo, hi = z[zona]
        voltas = [vt for c in corridas for vt in (c.get("voltas") or []) if vt.get("average_speed")]
        rapidas = [vt for vt in voltas if _kmh(vt["average_speed"]) >= lo - 0.4]
        if rapidas and len(rapidas) < len(voltas):
            media = sum(_kmh(vt["average_speed"]) for vt in rapidas) / len(rapidas)
            status = ("✅ dentro da zona" if lo - 0.2 <= media <= hi + 0.2 else
                      "acima da zona: segure um pouco, o objetivo é terminar o último tão bem quanto o primeiro"
                      if media > hi + 0.2 else "um pouco abaixo da zona")
            linhas.append(f"   Blocos {zona}: {len(rapidas)} voltas rápidas, média {media:.1f} km/h "
                          f"(zona {lo:.1f}–{hi:.1f}) — {status}.")
        else:
            linhas.append(f"   Não deu para separar os blocos {zona} nas voltas do relógio. Dica: aperte o botão "
                          "de volta (lap) no início e no fim de cada bloco.")
    else:
        lo, hi = leve
        v = _kmh(max(corridas, key=lambda c: c.get("distance") or 0).get("average_speed") or 0)
        if v > hi + 0.3:
            linhas.append(f"   Ritmo: {v:.1f} km/h, acima da zona leve ({lo:.1f}–{hi:.1f}). Rodagem e longão "
                          "rendem mais em ritmo de conversa.")
        else:
            linhas.append(f"   Ritmo: {v:.1f} km/h, dentro do leve ({lo:.1f}–{hi:.1f}) ✅."
                          if v >= lo - 0.5 else f"   Ritmo: {v:.1f} km/h, bem tranquilo (zona leve {lo:.1f}–{hi:.1f}).")
    return "\n".join(linhas)
