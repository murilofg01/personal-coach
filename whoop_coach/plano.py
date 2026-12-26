"""Plano de treino da Meia Maratona do Rio (32 semanas, a partir de 19/10/2026).

Copiado da tarefa agendada "Treino diário — Meia Maratona do Rio" (ajuste de 15/12/2026).
Devolve, para cada dia, o que está planejado na academia, na corrida e no futebol.
"""
from __future__ import annotations

import re
from datetime import date

INICIO = date(2026, 10, 19)
FIM = date(2027, 5, 30)
FERIAS = (date(2026, 11, 21), date(2027, 1, 31))
SEMANAS_10_11 = (date(2026, 12, 21), date(2027, 1, 3))
ALIVIO = {4, 8, 11, 16, 20, 24, 27}

# semana: (segunda km, quarta, sexta km, longão de domingo)
TABELA = {
    1: (6, "7 km: fartlek 6× (1 min forte / 2 min leve)", 5, "10"),
    2: (6, "7 km: 2× 10 min moderado (3 min trote)", 5, "10"),
    3: (6, "7 km: 3× 1 km forte (2 min trote)", 5, "11"),
    4: (5, "6 km leve + 6 strides no final", 4, "8"),
    5: (7, "8 km: 20 min contínuos moderado", 5, "12"),
    6: (7, "8 km: 4× 1 km forte (2 min trote)", 6, "12"),
    7: (7, "8 km: 2× 12 min moderado (3 min trote)", 6, "13"),
    8: (6, "7 km: 3× 1 km RP (2 min trote)", 5, "10"),
    9: (7, "9 km: 5× 1 km forte (2 min trote)", 6, "14"),
    10: (6, "7 km: fartlek 8× (1 min forte / 2 min leve)", 5, "13"),
    11: (5, "6 km leve + 6 strides", 5, "10"),
    12: (7, "8 km: 25 min contínuos moderado", 6, "15"),
    13: (7, "9 km: 5× 1 km forte (2 min trote)", 6, "16"),
    14: (7, "9 km: 2× 15 min moderado (3 min trote)", 6, "17"),
    15: (8, "10 km: 6× 1 km forte (2 min trote)", 6, "18"),
    16: (6, "7 km: 2× 1,5 km RP (2 min trote)", 5, "13"),
    17: (7, "8 km: 25 min contínuos moderado", 6, "17"),
    18: (8, "10 km: 6× 1 km forte (2 min trote)", 6, "18"),
    19: (8, "10 km: 30 min contínuos moderado", 6, "19"),
    20: (6, "6 km leve + 6 strides", 5, "13"),
    21: (8, "10 km: 2× 3 km RP (3 min trote)", 6, "18"),
    22: (8, "10 km: 6× 1 km forte (2 min trote)", 6, "19"),
    23: (8, "10 km: 3× 2 km RP (2 min trote)", 6, "20 (últimos 3 km em RP)"),
    24: (6, "7 km: 20 min contínuos moderado", 5, "13"),
    25: (8, "10 km: 5× 1 km forte (2 min trote)", 6, "16"),
    26: (7, "9 km: 2× 2 km RP (3 min trote)", 5, "21"),
    27: (5, "7 km leve + 6 strides", 5, "12"),
    28: (8, "10 km: 35 min contínuos moderado", 6, "16 (últimos 4 km em RP)"),
    29: (8, "10 km: 5× 1 km forte (2 min trote)", 6, "20 (últimos 5 km em RP)"),
    30: (7, "9 km: 2× 2,5 km RP (3 min trote)", 6, "16"),
    31: (6, "8 km: 2× 10 min moderado (3 min trote)", 5, "12"),
    32: (5, "5 km: 3× 3 min RP (2 min trote)", 3, ""),
}

# Zonas em km/h por fase: leve, RP, moderado, forte.
def zonas(semana: int) -> dict[str, tuple[float, float]]:
    if semana <= 12:
        return {"leve": (7.5, 8.0), "RP": (8.6, 8.8), "moderado": (9.2, 9.6), "forte": (10.0, 10.3)}
    if semana <= 16:
        return {"leve": (7.8, 8.3), "RP": (8.8, 9.0), "moderado": (9.4, 9.8), "forte": (10.2, 10.5)}
    if semana <= 20:
        return {"leve": (7.8, 8.3), "RP": (8.8, 9.0), "moderado": (9.6, 10.0), "forte": (10.4, 10.7)}
    return {"leve": (7.8, 8.3), "RP": (9.0, 9.2), "moderado": (9.6, 10.0), "forte": (10.6, 10.9)}


def _pace(kmh: float) -> str:
    seg = round(3600 / kmh)
    return f"{seg // 60}:{seg % 60:02d}"


def _zona_txt(nome: str, z: tuple[float, float]) -> str:
    return f"{z[0]:.1f}–{z[1]:.1f} km/h ({_pace(z[1])}–{_pace(z[0])}/km)"


def _rodagem(km: float, semana: int, rotulo: str = "rodagem leve") -> str:
    lo, hi = zonas(semana)["leve"]
    duracao = _faixa(km / hi * 60, km / lo * 60)
    return (f"{rotulo} de {km:g} km a {_zona_txt('leve', (lo, hi))}, "
            + ("" if duracao.startswith("cerca") else "cerca de ") + duracao)


def _faixa(a: float, b: float) -> str:
    if round(a) == round(b):
        return f"cerca de {_dur(a)}"
    if round(b) < 60:
        return f"{round(a)}–{round(b)} min"
    return f"{_dur(a)}–{_dur(b)}"


def _dur(minutos: float) -> str:
    m = round(minutos)
    return f"{m // 60}h{m % 60:02d}" if m >= 60 else f"{m} min"


TROTE_KMH = 7.5


def _meio(z: tuple[float, float]) -> float:
    return (z[0] + z[1]) / 2


def _qualidade(desc: str, semana: int, km_extra: int = 0) -> tuple[str, list[str]]:
    """Resumo do treino de quarta e as linhas de detalhe (aquecimento, principal, desaquecimento)."""
    m = re.match(r"(\d+) km(.*)", desc)
    total = int(m.group(1)) + km_extra
    resto = m.group(2).lstrip(":").strip()
    z = zonas(semana)
    leve = z["leve"]
    cabecalho = f"treino de qualidade, {total} km no total"

    # Rodagem leve com strides (semanas de alívio): não tem aquecimento separado.
    st = re.match(r"leve \+ (\d+) strides", resto)
    if st:
        km_rod = total
        return f"treino leve com strides, {total} km no total", [
            f"Rodagem leve de {km_rod} km a {_zona_txt('leve', leve)}, {_faixa(km_rod / leve[1] * 60, km_rod / leve[0] * 60)}",
            f"No final: {st.group(1)} strides de 15–20 s perto de 12 km/h, com 1 min caminhando entre eles",
        ]

    linhas = [f"Aquecimento: 2 km leve a {_zona_txt('leve', leve)}, {_faixa(2 / leve[1] * 60, 2 / leve[0] * 60)}"]
    tempo = 2 / _meio(leve) * 60
    km_principal = None

    if (f := re.match(r"fartlek (\d+)× \((\d+) min forte / (\d+) min leve\)", resto)):
        n, mf, ml = (int(x) for x in f.groups())
        km_principal = n * (mf / 60 * _meio(z["forte"]) + ml / 60 * _meio(leve))
        dur = n * (mf + ml)
        linhas.append(f"Principal: fartlek {n}×, alternando {mf} min forte a {_zona_txt('forte', z['forte'])} "
                      f"e {ml} min leve, {dur} min no total")
        tempo += dur
    elif (f := re.match(r"(\d+)× ([\d,]+) km (forte|RP) \((\d+) min trote\)", resto)):
        n, dist, zona, trote = int(f.group(1)), float(f.group(2).replace(",", ".")), f.group(3), int(f.group(4))
        v = z[zona]
        bloco = _faixa(dist / v[1] * 60, dist / v[0] * 60)
        km_principal = n * dist + (n - 1) * trote / 60 * TROTE_KMH
        linhas.append(f"Principal: {n}× {dist:g} km {zona} a {_zona_txt(zona, v)}, {bloco} cada, "
                      f"com {trote} min de trote entre eles")
        tempo += n * dist / _meio(v) * 60 + (n - 1) * trote
    elif (f := re.match(r"(\d+)× (\d+) min (moderado|RP) \((\d+) min trote\)", resto)):
        n, mins, zona, trote = (int(f.group(1)), int(f.group(2)), f.group(3), int(f.group(4)))
        v = z[zona]
        km_principal = n * mins / 60 * _meio(v) + (n - 1) * trote / 60 * TROTE_KMH
        linhas.append(f"Principal: {n}× {mins} min {zona} a {_zona_txt(zona, v)}, "
                      f"com {trote} min de trote entre eles ({n * mins + (n - 1) * trote} min)")
        tempo += n * mins + (n - 1) * trote
    elif (f := re.match(r"(\d+) min contínuos (moderado|RP)", resto)):
        mins, zona = int(f.group(1)), f.group(2)
        v = z[zona]
        km_principal = mins / 60 * _meio(v)
        linhas.append(f"Principal: {mins} min contínuos {zona} a {_zona_txt(zona, v)} (~{km_principal:.1f} km)")
        tempo += mins

    if km_principal is None:  # formato desconhecido: mostra o texto do plano
        return f"{cabecalho}: {resto}", []

    desaq = max(round((total - 2 - km_principal) * 2) / 2, 0.5)
    linhas.append(f"Desaquecimento: {desaq:g} km leve, {_faixa(desaq / leve[1] * 60, desaq / leve[0] * 60)}"
                  + (f" (já com o +{km_extra} km das férias)" if km_extra else ""))
    tempo += desaq / _meio(leve) * 60
    linhas.append(f"Tempo total: cerca de {_dur(tempo)}")
    return cabecalho, linhas


def semana_do_plano(dia: date) -> int | None:
    if not INICIO <= dia <= FIM:
        return None
    return min((dia - INICIO).days // 7 + 1, 32)


def treino_do_dia(dia: date) -> dict | None:
    """{"semana", "corrida", "academia", "futebol", "nota"} ou None fora do plano."""
    semana = semana_do_plano(dia)
    if semana is None:
        return None
    seg_km, quarta, sex_km, longao = TABELA[semana]
    wd = dia.weekday()
    t = {"semana": semana}

    # Datas especiais.
    especiais = {
        date(2027, 4, 17): {"nota": "descanso total, sem futebol: véspera dos seus primeiros 21 km. "
                                    "Hidratação, jantar com carboidrato e dormir cedo."},
        date(2027, 4, 18): {"corrida": "hoje é o dia dos seus primeiros 21 km! " + _rodagem(21, semana, "Ritmo leve")
                                       + ". Gel a cada ~45 min, pode caminhar 1 min a cada 10 min"},
        date(2027, 5, 29): {"corrida": "PROVA, Meia Maratona do Rio! Largue a 8,8 km/h nos primeiros 5 km, "
                                       "depois 9,0–9,2 km/h; acelere só depois do km 16 se estiver bem"},
        date(2027, 5, 30): {"nota": "descanso, só uma caminhada leve. Parabéns!"},
    }
    if dia in especiais:
        return t | especiais[dia]

    ferias = FERIAS[0] <= dia <= FERIAS[1]
    sem_10_11 = SEMANAS_10_11[0] <= dia <= SEMANAS_10_11[1]
    meia_serie = semana in ALIVIO or semana == 26

    if sem_10_11 or not ferias:
        if wd == 0:
            t["corrida"] = _rodagem(seg_km, semana)
            t["academia"] = "costas e bíceps"
        elif wd == 2:
            t["corrida"], t["corrida_detalhe"] = _qualidade(quarta, semana)
            if semana < 32:
                t["academia"] = "braço" + (" (metade da carga)" if semana == 31 else "")
        elif wd == 3:
            if sem_10_11:
                t["academia"] = "perna completo" + (" (metade das séries)" if meia_serie else "")
                t["nota"] = "pare cada série com 1–2 repetições sobrando, pensando no longão de domingo."
            elif semana < 32:
                t["academia"] = "peito, ombro e tríceps" + (" (metade da carga)" if semana == 31 else "")
        elif wd == 4:
            t["corrida"] = (_rodagem(sex_km, semana) if semana < 32
                            else "3 km bem leve + 4 strides curtos")
            if sem_10_11:
                t["academia"] = "peito, ombro e tríceps (correr antes)"
            elif semana < 32:
                t["academia"] = "perna completo" + (" (metade das séries)" if meia_serie else "")
                t["nota"] = "pare cada série com 1–2 repetições sobrando: amanhã tem futebol e domingo longão."
        elif wd == 5 and not sem_10_11:
            t["futebol"] = "futebol" + (" mais leve ou por menos tempo: longão grande amanhã"
                                        if semana in {19, 22, 23, 25, 29, 31} else "")
        elif wd == 6:
            t["corrida"] = _rodagem(float(longao.split()[0]), semana, "longão em ritmo leve") + (
                f" ({longao.split('(', 1)[1]}" if "(" in longao else "")
    else:  # rotina de férias
        if wd == 0:
            t["futebol"] = "futebol"
            t["academia"] = "costas e bíceps"
        elif wd == 2:
            t["corrida"], t["corrida_detalhe"] = _qualidade(quarta, semana, km_extra=1)
            t["academia"] = "braço"
        elif wd == 3:
            t["academia"] = "perna completo" + (" (metade das séries)" if meia_serie else "")
            t["nota"] = "pare cada série com 1–2 repetições sobrando, pensando no longão de domingo."
        elif wd == 4:
            t["corrida"] = _rodagem(sex_km + 2, semana)
            t["academia"] = "peito, ombro e tríceps (correr antes)"
        elif wd == 6:
            t["corrida"] = _rodagem(float(longao.split()[0]), semana, "longão em ritmo leve")
    return t
