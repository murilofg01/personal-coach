"""Manda as corridas do plano para o calendário do Garmin Connect como treinos estruturados.

O relógio (Forerunner 165) mostra cada bloco, vibra na troca e avisa se o pace sai da zona.
Roda no Python 3.12 da pasta .venv:
  .venv/bin/python whoop_coach/garmin_treinos.py ver 2026-12-30       # mostra o treino de um dia, sem enviar
  .venv/bin/python whoop_coach/garmin_treinos.py sincronizar [dias]    # envia hoje + próximos dias (padrão 7)
Os treinos enviados ficam anotados em dados/garmin_agendados.json; se o plano mudar, o treino é refeito.
"""
import hashlib
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plano import TABELA, TROTE_KMH, semana_do_plano, treino_do_dia, zonas  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
REGISTRO = RAIZ / "dados" / "garmin_agendados.json"
PREFIXO = "Meia Rio"
DIAS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]

TIPOS = {"warmup": (1, 1), "cooldown": (2, 2), "interval": (3, 3), "recovery": (4, 4), "repeat": (6, 6)}


def _ms(kmh: float) -> float:
    return round(kmh / 3.6, 4)


def _pace(kmh: float) -> str:
    s = round(3600 / kmh)
    return f"{s // 60}:{s % 60:02d}"


# ---------- passos no formato da Garmin ----------
def passo(tipo: str, *, km: float | None = None, seg: float | None = None, zona: tuple | None = None,
          nota: str | None = None) -> dict:
    tid, ordem = TIPOS[tipo]
    p = {"type": "ExecutableStepDTO",
         "stepType": {"stepTypeId": tid, "stepTypeKey": tipo, "displayOrder": ordem}}
    if km is not None:
        p["endCondition"] = {"conditionTypeId": 3, "conditionTypeKey": "distance", "displayOrder": 3, "displayable": True}
        p["endConditionValue"] = round(km * 1000)
        p["preferredEndConditionUnit"] = {"unitKey": "kilometer"}
    elif seg is not None:
        p["endCondition"] = {"conditionTypeId": 2, "conditionTypeKey": "time", "displayOrder": 2, "displayable": True}
        p["endConditionValue"] = round(seg)
    else:
        p["endCondition"] = {"conditionTypeId": 1, "conditionTypeKey": "lap.button", "displayOrder": 1, "displayable": True}
    if zona:
        p["targetType"] = {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "pace.zone", "displayOrder": 6}
        p["targetValueOne"], p["targetValueTwo"] = _ms(zona[0]), _ms(zona[1])  # mais lento, mais rápido
    else:
        p["targetType"] = {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target", "displayOrder": 1}
    if nota:
        p["description"] = nota
    return p


def repetir(n: int, passos: list, sem_ultimo_descanso: bool = False) -> dict:
    return {"type": "RepeatGroupDTO",
            "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat", "displayOrder": 6},
            "numberOfIterations": n, "workoutSteps": passos, "smartRepeat": False,
            "endCondition": {"conditionTypeId": 7, "conditionTypeKey": "iterations", "displayOrder": 7, "displayable": False},
            "endConditionValue": float(n), "skipLastRestStep": sem_ultimo_descanso}


def _numerar(passos: list, cont: list, grupo: int | None = None) -> None:
    for p in passos:
        cont[0] += 1
        p["stepOrder"] = cont[0]
        if p["type"] == "RepeatGroupDTO":
            cont[1] += 1
            p["childStepId"] = cont[1]
            _numerar(p["workoutSteps"], cont, cont[1])
        elif grupo:
            p["childStepId"] = grupo


# ---------- do plano para os passos ----------
def _meio(z):
    return (z[0] + z[1]) / 2


def _qualidade(desc: str, semana: int, km_extra: int):
    """Mesma leitura do plano.py, mas devolvendo passos para o relógio."""
    z = zonas(semana)
    leve = z["leve"]
    m = re.match(r"(\d+) km(.*)", desc)
    total = int(m.group(1)) + km_extra
    resto = m.group(2).lstrip(":").strip()

    st = re.match(r"(?:(\d+) km )?(?:bem )?leve \+ (\d+) strides", resto) or re.match(r"leve \+ (\d+) strides", resto)
    if st:
        n = int(st.groups()[-1])
        return f"Leve + {n} strides", [
            passo("interval", km=total, zona=leve, nota="Rodagem leve"),
            repetir(n, [passo("interval", seg=20, nota="Stride: 15–20 s perto de 12 km/h"),
                        passo("recovery", seg=60, nota="Caminhando")], True),
        ]

    passos = [passo("warmup", km=2, zona=leve, nota="Aquecimento leve")]
    km_principal, nome = None, None
    if (f := re.match(r"fartlek (\d+)× \((\d+) min forte / (\d+) min leve\)", resto)):
        n, mf, ml = (int(x) for x in f.groups())
        km_principal = n * (mf / 60 * _meio(z["forte"]) + ml / 60 * _meio(leve))
        passos.append(repetir(n, [passo("interval", seg=mf * 60, zona=z["forte"], nota="Forte"),
                                  passo("recovery", seg=ml * 60, zona=leve, nota="Leve")]))
        nome = f"Fartlek {n}x {mf}' forte / {ml}' leve"
    elif (f := re.match(r"(\d+)× ([\d,]+) km (forte|RP) \((\d+) min trote\)", resto)):
        n, dist, zn, trote = int(f.group(1)), float(f.group(2).replace(",", ".")), f.group(3), int(f.group(4))
        km_principal = n * dist + (n - 1) * trote / 60 * TROTE_KMH
        passos.append(repetir(n, [passo("interval", km=dist, zona=z[zn], nota=zn),
                                  passo("recovery", seg=trote * 60, nota="Trote")], True))
        nome = f"{n}x {dist:g} km {zn}"
    elif (f := re.match(r"(\d+)× (\d+) min (moderado|RP) \((\d+) min trote\)", resto)):
        n, mins, zn, trote = int(f.group(1)), int(f.group(2)), f.group(3), int(f.group(4))
        km_principal = n * mins / 60 * _meio(z[zn]) + (n - 1) * trote / 60 * TROTE_KMH
        passos.append(repetir(n, [passo("interval", seg=mins * 60, zona=z[zn], nota=zn),
                                  passo("recovery", seg=trote * 60, nota="Trote")], True))
        nome = f"{n}x {mins}' {zn}"
    elif (f := re.match(r"(\d+) min contínuos (moderado|RP)", resto)):
        mins, zn = int(f.group(1)), f.group(2)
        km_principal = mins / 60 * _meio(z[zn])
        passos.append(passo("interval", seg=mins * 60, zona=z[zn], nota=f"{mins} min contínuos {zn}"))
        nome = f"{mins}' contínuos {zn}"
    if km_principal is None:
        return None
    desaq = max(round((total - 2 - km_principal) * 2) / 2, 0.5)
    passos.append(passo("cooldown", km=desaq, zona=leve, nota="Desaquecimento leve"))
    return nome, passos


def treino_garmin(dia: date) -> dict | None:
    """Treino estruturado do dia, ou None se não há corrida."""
    t = treino_do_dia(dia)
    if not t or not t.get("corrida"):
        return None
    semana = t["semana"]
    z = zonas(semana)
    texto = t["corrida"]

    if dia == date(2027, 5, 29):  # prova
        nome, passos = "PROVA Meia Maratona do Rio", [
            passo("interval", km=5, zona=(8.7, 8.9), nota="Largada controlada: 8,8 km/h"),
            passo("interval", km=11, zona=(9.0, 9.2), nota="Ritmo de prova"),
            passo("interval", km=5.1, zona=(9.0, 9.6), nota="Depois do km 16: acelere se estiver bem")]
    elif t.get("corrida_detalhe") is not None and dia.weekday() == 2:
        m = re.search(r"(\d+) km no total", texto)
        desc = TABELA[semana][1]
        km_extra = int(m.group(1)) - int(re.match(r"(\d+)", desc).group(1)) if m else 0
        r = _qualidade(desc, semana, km_extra)
        if not r:
            return None
        nome, passos = r
    elif (st := re.match(r"(\d+) km bem leve \+ (\d+) strides", texto)):
        n = int(st.group(2))
        nome, passos = f"Leve + {n} strides", [
            passo("interval", km=int(st.group(1)), zona=z["leve"], nota="Bem leve"),
            repetir(n, [passo("interval", seg=15, nota="Stride curto"), passo("recovery", seg=60, nota="Caminhando")], True)]
    else:
        m = re.search(r"de ([\d.,]+) km", texto) or re.search(r"([\d.,]+) km", texto)
        if not m:
            return None
        km = float(m.group(1).replace(",", "."))
        rp = re.search(r"últimos (\d+) km em RP", texto)
        longao = "longão" in texto or dia == date(2027, 4, 18)
        nome = ("Primeiros 21 km" if dia == date(2027, 4, 18) else
                f"Longão {km:g} km" if longao else f"Rodagem leve {km:g} km")
        if rp:
            x = int(rp.group(1))
            passos = [passo("interval", km=km - x, zona=z["leve"], nota="Leve"),
                      passo("interval", km=x, zona=z["RP"], nota="Ritmo de prova")]
            nome += f" (últimos {x} em RP)"
        else:
            passos = [passo("interval", km=km, zona=z["leve"], nota="Ritmo leve, de conversa")]

    _numerar(passos, [0, 0])
    titulo = f"{PREFIXO} · {DIAS[dia.weekday()]} {dia:%d/%m} · {nome}"
    desc = (f"Semana {semana} de 32 do plano da Meia Maratona do Rio. Zonas: leve {_pace(z['leve'][1])}–{_pace(z['leve'][0])}/km, "
            f"RP {_pace(z['RP'][1])}–{_pace(z['RP'][0])}, moderado {_pace(z['moderado'][1])}–{_pace(z['moderado'][0])}, "
            f"forte {_pace(z['forte'][1])}–{_pace(z['forte'][0])}.")
    return {"workoutName": titulo[:80], "description": desc,
            "sportType": {"sportTypeId": 1, "sportTypeKey": "running", "displayOrder": 1},
            "estimatedDurationInSecs": round(_duracao(passos, z)),
            "workoutSegments": [{"segmentOrder": 1,
                                 "sportType": {"sportTypeId": 1, "sportTypeKey": "running", "displayOrder": 1},
                                 "workoutSteps": passos}]}


def _duracao(passos: list, z: dict) -> float:
    tot = 0.0
    for p in passos:
        if p["type"] == "RepeatGroupDTO":
            tot += p["numberOfIterations"] * _duracao(p["workoutSteps"], z)
        elif p["endCondition"]["conditionTypeKey"] == "time":
            tot += p["endConditionValue"]
        elif p["endCondition"]["conditionTypeKey"] == "distance":
            v = (p.get("targetValueOne", 0) + p.get("targetValueTwo", 0)) / 2 or z["leve"][0] / 3.6
            tot += p["endConditionValue"] / v
    return tot


def resumo(w: dict) -> str:
    """Texto legível do treino (para conferir)."""
    linhas = [w["workoutName"], f"  duração estimada: {round(w['estimatedDurationInSecs'] / 60)} min"]

    def fmt(p, ind="  "):
        if p["type"] == "RepeatGroupDTO":
            linhas.append(f"{ind}Repetir {p['numberOfIterations']}x:")
            for q in p["workoutSteps"]:
                fmt(q, ind + "   ")
            return
        c = p["endCondition"]["conditionTypeKey"]
        fim = (f"{p['endConditionValue'] / 1000:g} km" if c == "distance" else
               f"{p['endConditionValue'] // 60:.0f}:{p['endConditionValue'] % 60:02.0f} min" if c == "time" else "até LAP")
        alvo = ""
        if p["targetType"]["workoutTargetTypeKey"] == "pace.zone":
            alvo = f" @ {_pace(p['targetValueTwo'] * 3.6)}–{_pace(p['targetValueOne'] * 3.6)}/km"
        linhas.append(f"{ind}{p['stepType']['stepTypeKey']}: {fim}{alvo} ({p.get('description', '')})")

    for p in w["workoutSegments"][0]["workoutSteps"]:
        fmt(p)
    return "\n".join(linhas)


# ---------- envio ----------
def sincronizar(dias: int = 7) -> None:
    from garmin_busca import conectar
    g = conectar(interativo=False)
    reg = json.loads(REGISTRO.read_text()) if REGISTRO.exists() else {}
    hoje = date.today()
    for i in range(dias + 1):
        d = hoje + timedelta(days=i)
        w = treino_garmin(d)
        chave = d.isoformat()
        h = hashlib.sha1(json.dumps(w, sort_keys=True).encode()).hexdigest() if w else None
        antigo = reg.get(chave)
        if antigo and antigo.get("hash") == h:
            continue
        if antigo:  # plano mudou: apaga o treino antigo (sai do calendário junto)
            try:
                g.delete_workout(antigo["workoutId"])
            except Exception:
                pass
            reg.pop(chave)
        if w:
            criado = g.upload_workout(w)
            wid = criado["workoutId"]
            g.schedule_workout(wid, chave)
            reg[chave] = {"workoutId": wid, "hash": h, "nome": w["workoutName"]}
            print(f"Enviado: {w['workoutName']}")
        REGISTRO.write_text(json.dumps(reg, indent=2, ensure_ascii=False))
    # limpa o registro de dias antigos
    reg = {k: v for k, v in reg.items() if k >= (hoje - timedelta(days=14)).isoformat()}
    REGISTRO.write_text(json.dumps(reg, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "ver":
        dia = date.fromisoformat(sys.argv[2])
        w = treino_garmin(dia)
        print(resumo(w) if w else f"{dia:%d/%m}: sem corrida no plano.")
    elif cmd == "sincronizar":
        from garmin_busca import _trava
        trava = _trava()
        sincronizar(int(sys.argv[2]) if len(sys.argv) > 2 else 7)
    else:
        raise SystemExit(__doc__)
