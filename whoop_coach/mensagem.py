"""Transforma os dados brutos da Whoop numa mensagem diária em português."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .plano import treino_do_dia

DIAS = ["seg", "ter", "qua", "qui", "sex", "sab", "dom"]

ESPORTES_PT = {
    "running": "corrida", "cycling": "ciclismo", "weightlifting": "musculação",
    "functional-fitness": "treino funcional", "swimming": "natação", "walking": "caminhada",
    "hiit": "HIIT", "yoga": "yoga", "soccer": "futebol", "tennis": "tênis",
    "powerlifting": "powerlifting", "spin": "spinning", "crossfit": "crossfit",
}
FORCA = {"weightlifting", "functional-fitness", "powerlifting", "crossfit", "strength-trainer"}

# O que cada grupo muscular fortalece e como isso ajuda na corrida.
BENEFICIOS = {
    "biceps": "fortalece os flexores do cotovelo, deixando o balanço dos braços mais firme e econômico na corrida",
    "costas": "fortalece a cadeia posterior e melhora a postura, o que segura o tronco ereto no fim das provas longas",
    "peito": "dá estabilidade à parte de cima do tronco e ajuda a manter a respiração aberta com boa postura",
    "triceps": "ajuda o impulso dos braços para trás, que acompanha e ritma a passada",
    "ombros": "estabiliza a cintura escapular e reduz a tensão nos ombros em treinos longos",
    "pernas": "aumenta a força de cada passada e protege joelhos e tornozelos do impacto",
    "quadriceps": "absorve melhor o impacto, especialmente nas descidas, e protege os joelhos",
    "posterior": "dá mais potência à fase de impulsão e reduz o risco de lesão na posterior da coxa",
    "gluteos": "é o principal motor da passada: mais glúteo significa mais velocidade e quadril estável",
    "panturrilha": "melhora a propulsão e protege o tendão de Aquiles",
    "core": "estabiliza o tronco, evitando que a técnica desmonte quando bate o cansaço",
}
NOMES = {"biceps": "Bíceps", "costas": "Costas", "peito": "Peito", "triceps": "Tríceps",
         "ombros": "Ombros", "pernas": "Pernas", "quadriceps": "Quadríceps", "posterior": "Posterior de coxa",
         "gluteos": "Glúteos", "panturrilha": "Panturrilha", "core": "Core"}
SINONIMOS = {"bíceps": "biceps", "tríceps": "triceps", "glúteos": "gluteos", "quadríceps": "quadriceps",
             "abdomen": "core", "abdômen": "core", "abdominal": "core", "ombro": "ombros",
             "perna": "pernas", "glúteo": "gluteos", "lombar": "costas", "dorsal": "costas"}


# ---------- utilidades ----------
def hm(ms: float) -> str:
    minutos = round(ms / 60000)
    sinal = "-" if minutos < 0 else ""
    h, m = divmod(abs(minutos), 60)
    return f"{sinal}{h}h{m:02d}" if h else f"{sinal}{m} min"


def parse_dt(s: str, tz: ZoneInfo) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(tz)


def esporte_pt(nome: str) -> str:
    return ESPORTES_PT.get((nome or "").lower(), (nome or "treino").replace("-", " "))


def kcal(kj: float | None) -> float:
    return (kj or 0) / 4.184


COMPOSTOS = {"braço": ["biceps", "triceps"], "braços": ["biceps", "triceps"],
             "perna completo": ["pernas", "gluteos", "posterior", "panturrilha"],
             "perna completa": ["pernas", "gluteos", "posterior", "panturrilha"]}


def grupos_musculares(texto: str) -> list[str]:
    grupos = []
    texto = re.sub(r"\(.*?\)", "", texto.lower())  # tira observações entre parênteses
    for parte in texto.replace(" e ", ",").split(","):
        p = parte.strip()
        for g in COMPOSTOS.get(p, [SINONIMOS.get(p, p)]):
            if g in BENEFICIOS and g not in grupos:
                grupos.append(g)
    return grupos


def scored(records: list[dict]) -> list[dict]:
    return [r for r in records if r.get("score_state") == "SCORED" and r.get("score")]


# ---------- seções ----------
def secao_recuperacao(dados: dict, tz) -> tuple[str, int | None]:
    recs = sorted(scored(dados["recoveries"]), key=lambda r: r["created_at"], reverse=True)
    if not recs:
        return "🔋 Recuperação: a Whoop ainda não calculou a de hoje.", None
    s = recs[0]["score"]
    rec = round(s["recovery_score"])
    faixa = "🟢 verde" if rec >= 67 else "🟡 amarela" if rec >= 34 else "🔴 vermelha"
    linhas = [f"🔋 Recuperação de hoje: {rec}% (faixa {faixa})."]
    hrv = s.get("hrv_rmssd_milli")
    anteriores = [r["score"]["hrv_rmssd_milli"] for r in recs[1:8] if r["score"].get("hrv_rmssd_milli")]
    if hrv and anteriores:
        media = sum(anteriores) / len(anteriores)
        dif = (hrv - media) / media * 100
        tendencia = "acima" if dif >= 0 else "abaixo"
        linhas.append(f"   Variabilidade cardíaca (VFC) de {hrv:.0f} ms, {abs(dif):.0f}% {tendencia} da sua média de 7 dias"
                      + (" — sinal de sistema nervoso descansado." if dif >= 5 else
                         " — o corpo ainda está assimilando a carga recente." if dif <= -5 else "."))
    if s.get("resting_heart_rate"):
        linhas.append(f"   Frequência cardíaca de repouso: {s['resting_heart_rate']:.0f} bpm.")
    estresse = linha_estresse(s, recs[1:8])
    if estresse:
        linhas.append(estresse)
    return "\n".join(linhas), rec


def linha_estresse(s: dict, anteriores: list[dict]) -> str:
    """Estimativa de estresse fisiológico: a API da Whoop não entrega o Monitor de Estresse do app,
    então comparamos VFC e FC de repouso desta noite com a média dos 7 dias anteriores."""
    hrvs = [r["score"]["hrv_rmssd_milli"] for r in anteriores if r["score"].get("hrv_rmssd_milli")]
    fcs = [r["score"]["resting_heart_rate"] for r in anteriores if r["score"].get("resting_heart_rate")]
    if not (s.get("hrv_rmssd_milli") and s.get("resting_heart_rate") and hrvs and fcs):
        return ""
    dif_hrv = (s["hrv_rmssd_milli"] - sum(hrvs) / len(hrvs)) / (sum(hrvs) / len(hrvs)) * 100
    dif_fc = s["resting_heart_rate"] - sum(fcs) / len(fcs)
    pontos = (2 if dif_hrv <= -10 else 1 if dif_hrv <= -5 else 0) + (2 if dif_fc >= 4 else 1 if dif_fc >= 2 else 0)
    if pontos == 0:
        nivel, dica = "🟢 baixo", "corpo tranquilo."
    elif pontos <= 2:
        nivel, dica = "🟡 moderado", "vale pegar leve no café e reservar uns minutos de respiração lenta."
    else:
        nivel, dica = "🔴 alto", ("o corpo está sob carga (treino, sono curto, álcool, doença ou estresse do dia a dia). "
                                 "Respiração lenta 5 min, hidratação e treino mais leve hoje.")
    return (f"   🧠 Estresse do corpo (estimativa): {nivel}. VFC {dif_hrv:+.0f}% e FC de repouso "
            f"{dif_fc:+.0f} bpm vs sua média de 7 dias; {dica}")


DIAS_LONGOS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
EMOJI = {"corrida": "🏃", "futebol": "⚽", "musculação": "🏋️"}


def atividades_de_ontem(dados: dict, ontem: date, tz) -> list[dict]:
    """Treinos de ontem, juntando Garmin (distância, pace) e Whoop (strain, calorias) do mesmo horário."""
    from .pos_treino import _sobrepoe, _tipo_whoop, _utc
    whoop = [w for w in treinos_do_dia(dados, ontem, tz) if _tipo_whoop(w)]
    saida, usados = [], set()
    for g in dados.get("strava") or []:
        ini = _utc(g["start_gmt"]) if g.get("start_gmt") else None
        dur = g.get("elapsed_time") or g.get("moving_time") or 0
        par = next((w for w in whoop if ini and w["id"] not in usados
                    and _sobrepoe(ini, ini + timedelta(seconds=dur), _utc(w["start"]), _utc(w["end"]))), None)
        if par:
            usados.add(par["id"])
        s = (par or {}).get("score") or {}
        saida.append({"tipo": "corrida", "ini": ini or datetime.min.replace(tzinfo=tz), "dur_s": dur,
                      "mov_s": g.get("moving_time") or dur,
                      "km": (g.get("distance") or 0) / 1000, "kcal": kcal(s.get("kilojoule")) or g.get("calories"),
                      "strain": s.get("strain")})
    for w in whoop:
        if w["id"] in usados:
            continue
        s = w["score"]
        saida.append({"tipo": _tipo_whoop(w), "ini": _utc(w["start"]),
                      "dur_s": (_utc(w["end"]) - _utc(w["start"])).total_seconds(),
                      "km": (s.get("distance_meter") or 0) / 1000, "kcal": kcal(s.get("kilojoule")),
                      "strain": s.get("strain")})
    return sorted(saida, key=lambda a: a["ini"])


def secao_ontem(dados: dict, cfg: dict, hoje: date, tz) -> str:
    ontem = hoje - timedelta(days=1)
    linhas = [f"📊 Seu dia ontem ({DIAS_LONGOS[ontem.weekday()]}, {ontem:%d/%m}):"]
    ciclos = sorted([c for c in scored(dados.get("cycles") or []) if c.get("end")
                     and parse_dt(c["end"], tz).date() in (ontem, hoje)], key=lambda c: c["end"])
    if ciclos:
        sc = ciclos[-1]["score"]
        st = sc.get("strain") or 0
        faixa = ("leve" if st < 10 else "moderado" if st < 14 else "alto" if st < 18 else "muito alto")
        linhas.append(f"   Esforço do dia (strain): {st:.1f} ({faixa}) · {kcal(sc.get('kilojoule')):.0f} kcal gastas no total.")

    feitos = atividades_de_ontem(dados, ontem, tz)
    if feitos:
        linhas.append("   Treinos:")
        for a in feitos:
            det = f"{hm(a['dur_s'] * 1000)}"
            if a["tipo"] == "corrida" and a["km"]:
                pace = a.get("mov_s", a["dur_s"]) / 60 / a["km"]
                det = f"{a['km']:.1f} km em {det} (pace {_pace(pace)})"
            extras = [f"{a['kcal']:.0f} kcal" if a.get("kcal") else "", f"strain {a['strain']:.1f}" if a.get("strain") else ""]
            linhas.append(f"   • {EMOJI.get(a['tipo'], '✅')} {a['tipo'].capitalize()}: " + ", ".join([det] + [e for e in extras if e]) + ".")
    else:
        linhas.append("   Nenhum treino registrado: dia de descanso, que também faz parte do treino.")

    plano = rotina_do_dia(cfg, ontem)
    tipos = {a["tipo"] for a in feitos}
    itens = [(k, rotulo) for k, rotulo in (("corrida", "corrida"), ("academia", "academia"), ("futebol", "futebol"))
             if plano.get(k)]
    if itens:
        feito = {"corrida": "corrida" in tipos, "academia": "musculação" in tipos, "futebol": "futebol" in tipos}
        marcas = " · ".join(f"{'✅' if feito[k] else '❌'} {rotulo}" for k, rotulo in itens)
        faltou = [rotulo for k, rotulo in itens if not feito[k]]
        linhas.append(f"   Plano de ontem: {marcas}."
                      + (" Tudo cumprido 👏" if not faltou else
                         " Se você fez e não aparece, a Whoop não registrou essa atividade." if "academia" in faltou and len(faltou) == 1 else ""))
    elif feitos:
        linhas.append("   Era dia de descanso no plano: cuide para não roubar energia do próximo treino.")
    return "\n".join(linhas)


def secao_sono(dados: dict, cfg: dict, tz) -> str:
    sonos = sorted([s for s in scored(dados["sleeps"]) if not s.get("nap")],
                   key=lambda s: s["end"], reverse=True)
    if not sonos:
        return "😴 Sono: nenhuma noite registrada ainda."
    sono = sonos[0]
    sc = sono["score"]
    st, need = sc["stage_summary"], sc["sleep_needed"]
    dormido = (st["total_light_sleep_time_milli"] + st["total_slow_wave_sleep_time_milli"]
               + st["total_rem_sleep_time_milli"])
    necessario = (need["baseline_milli"] + need["need_from_sleep_debt_milli"]
                  + need["need_from_recent_strain_milli"] + need.get("need_from_recent_nap_milli", 0))
    falta = necessario - dormido

    linhas = [f"😴 Esta noite seu corpo descansou por {hm(dormido)} (de {hm(st['total_in_bed_time_milli'])} na cama)."]
    if falta > 5 * 60000:
        linhas.append(f"   Para estar 100% recuperado você precisava de {hm(necessario)} — faltaram {hm(falta)} de sono.")
    else:
        linhas.append(f"   Você dormiu tudo o que precisava ({hm(necessario)}). Excelente! ✅")
    linhas.append(f"   Sono profundo: {hm(st['total_slow_wave_sleep_time_milli'])} · REM: {hm(st['total_rem_sleep_time_milli'])}"
                  + (f" · Desempenho do sono: {sc['sleep_performance_percentage']:.0f}%" if sc.get("sleep_performance_percentage") else ""))

    # Sugestão para hoje à noite: base + dívida que ficou, ajustada pela eficiência.
    hoje_noite = need["baseline_milli"] + min(max(falta, 0) * 0.5, 30 * 60000)  # paga a dívida aos poucos
    eficiencia = (sc.get("sleep_efficiency_percentage") or 90) / 100
    na_cama = hoje_noite / eficiencia
    acordar = datetime.combine(date.today(), datetime.strptime(cfg.get("horario_acordar", "06:30"), "%H:%M").time())
    deitar = (acordar - timedelta(milliseconds=na_cama)).strftime("%H:%M")
    linhas.append(f"   👉 Hoje à noite: mire em {hm(hoje_noite)} de sono — deite por volta das {deitar} "
                  f"para acordar às {acordar:%H:%M}.")
    return "\n".join(linhas)


def secao_peso(dados: dict, historico: dict, hoje: date, tz) -> str:
    peso = historico.get(hoje.isoformat())
    anteriores = sorted(d for d in historico if d < hoje.isoformat())
    if peso is None:
        return ""
    if not anteriores:
        return f"⚖️ Peso de hoje: {peso:.1f} kg (primeiro registro — amanhã já comparo com hoje)."
    ref = anteriores[-1]
    delta_g = round((peso - historico[ref]) * 1000)
    quando = "ontem" if ref == (hoje - timedelta(days=1)).isoformat() else f"{date.fromisoformat(ref):%d/%m}"
    if abs(delta_g) < 50:
        return f"⚖️ Seu peso ficou estável ({peso:.1f} kg) em relação a {quando}."

    treinos = treinos_do_dia(dados, hoje - timedelta(days=1), tz)
    verbo = "diminuiu" if delta_g < 0 else "aumentou"
    texto = f"⚖️ Seu peso {verbo} {abs(delta_g)} g de {quando} para hoje ({peso:.1f} kg)"
    if delta_g < 0 and treinos:
        principal = max(treinos, key=lambda w: kcal(w["score"].get("kilojoule")))
        texto += (f", provavelmente por conta do seu treino de {esporte_pt(principal['sport_name'])} "
                  f"({kcal(principal['score'].get('kilojoule')):.0f} kcal). Boa parte disso costuma ser água "
                  f"perdida no suor — capriche na hidratação hoje.")
    elif delta_g > 0 and treinos:
        texto += (". Depois de treino forte é normal o corpo reter água e glicogênio para reparar "
                  "os músculos — não é gordura.")
    else:
        texto += ". Variações desse tamanho de um dia para o outro são normais (água, sal, alimentação)."
    return texto


def treinos_do_dia(dados: dict, dia: date, tz) -> list[dict]:
    return [w for w in scored(dados["workouts"]) if parse_dt(w["start"], tz).date() == dia]


def secao_treinos(dados: dict, cfg: dict, hoje: date, tz) -> str:
    ontem = hoje - timedelta(days=1)
    treinos = treinos_do_dia(dados, ontem, tz)
    if not treinos:
        return "🏃 Ontem foi dia de descanso — e descanso também faz parte do treino."
    anotacoes = cfg.get("anotacoes_treinos", {})
    linhas = ["🏋️ Treinos de ontem:"]
    for w in treinos:
        s = w["score"]
        nome = (w.get("sport_name") or "").lower()
        dur = (parse_dt(w["end"], tz) - parse_dt(w["start"], tz)).total_seconds() * 1000
        detalhe = f"   • {esporte_pt(nome).capitalize()}: {hm(dur)}, esforço {s['strain']:.1f}, {kcal(s.get('kilojoule')):.0f} kcal"
        if s.get("distance_meter"):
            km = s["distance_meter"] / 1000
            pace = dur / 60000 / km if km else 0
            detalhe += f", {km:.1f} km (pace {int(pace)}:{round(pace % 1 * 60):02d}/km)"
        linhas.append(detalhe + ".")

        if nome in FORCA:
            texto_grupos = anotacoes.get(ontem.isoformat()) or rotina_do_dia(cfg, ontem).get("academia", "")
            grupos = grupos_musculares(texto_grupos)
            if grupos:
                rotulo = re.sub(r" *\(.*?\)", "", texto_grupos)
                linhas.append(f"     Seu treino de {rotulo} vai te fortalecer e acelerar sua evolução na corrida:")
                linhas += [f"       – {NOMES[g]}: {BENEFICIOS[g]}." for g in grupos]
    return "\n".join(linhas)


def _corridas(dados: dict, tz, ini: date, fim: date) -> list[dict]:
    return [w for w in scored(dados["workouts"])
            if (w.get("sport_name") or "").lower() == "running" and (w["score"].get("distance_meter") or 0) > 0
            and ini <= parse_dt(w["start"], tz).date() <= fim]


def _tempo(min_total: float) -> str:
    h, m = divmod(round(min_total), 60)
    return f"{h}h{m:02d}" if h else f"{m} min"


def _pace(min_por_km: float) -> str:
    seg = round(min_por_km * 60)
    return f"{seg // 60}:{seg % 60:02d}/km"


def plano_prova(semanas_restantes: float, longao_atual: float, dist: float) -> tuple[str, float, str]:
    """Fase do ciclo, longão-alvo da semana (km) e orientação."""
    pico = round(dist * 0.9)  # longão máximo ~19 km para uma meia, 3 semanas antes
    if semanas_restantes <= 1:
        return "semana da prova", 0, "só trotes curtos e soltos. Descanse, hidrate-se e durma bem — o treino já está feito."
    if semanas_restantes <= 2:
        return "polimento", round(pico * 0.55), "reduza o volume em ~40% e mantenha alguns tiros curtos para as pernas ficarem afiadas."
    if semanas_restantes <= 3.5:
        return "pico", pico, "semana do maior longão do ciclo. Teste no longão o tênis, a roupa e o gel da prova."
    # Base e construção: o longão sobe aos poucos até o pico (~1 km por semana, com folga para semanas de alívio).
    alvo = min(pico, max(longao_atual, 6) + 1)
    if semanas_restantes > 12:
        return "base", alvo, "construa volume em ritmo confortável (dá para conversar correndo) e mantenha a musculação."
    return "construção", alvo, "inclua 1 treino de ritmo por semana (tempo run ou intervalado) além do longão."


def secao_prova(meta: dict, dados: dict, hoje: date, tz) -> list[str]:
    data = date.fromisoformat(meta["data"])
    dist = meta.get("distancia_km", 21.1)
    dias = (data - hoje).days
    if dias < 0:
        return [f"🏅 {meta['nome']}: prova realizada em {data:%d/%m/%Y}. Parabéns! Cadastre a próxima meta no config."]
    semanas = dias / 7
    linhas = [f"🏁 {meta['nome']}: faltam {dias} dias ({semanas:.0f} semanas) — prova em {data:%d/%m/%Y}."
              if dias else f"🏁 É HOJE! {meta['nome']}. Largue controlado e boa prova! 🎉"]
    if not dias:
        return linhas

    recentes = _corridas(dados, tz, hoje - timedelta(days=28), hoje)
    ultimas_2s = _corridas(dados, tz, hoje - timedelta(days=14), hoje)
    longao = max(((w["score"]["distance_meter"] or 0) / 1000 for w in ultimas_2s), default=0)
    vol_semana = sum(w["score"]["distance_meter"] for w in _corridas(dados, tz, hoje - timedelta(days=7), hoje - timedelta(days=1))) / 1000

    fase, alvo, dica = plano_prova(semanas, longao, dist)
    linhas.append(f"   Fase do treino: {fase}. Dica: {dica}")
    if alvo:
        alvo = round(alvo)
        status = "✅ já está no ponto" if longao >= alvo else f"faltam {alvo - longao:.1f} km para chegar lá"
        linhas.append(f"   Longão: o maior das últimas 2 semanas foi {longao:.1f} km ({longao / dist * 100:.0f}% da prova). "
                      f"Alvo desta semana: {alvo:.0f} km — {status}.")
    linhas.append(f"   Volume nos últimos 7 dias: {vol_semana:.1f} km.")

    # Previsão de tempo (fórmula de Riegel) a partir da corrida de 5 km+ mais forte dos últimos 28 dias.
    previsoes = []
    for w in recentes:
        km = w["score"]["distance_meter"] / 1000
        if km >= 5:
            minutos = (parse_dt(w["end"], tz) - parse_dt(w["start"], tz)).total_seconds() / 60
            previsoes.append(minutos * (dist / km) ** 1.06)
    if previsoes:
        prev = min(previsoes)
        linhas.append(f"   Previsão de tempo hoje: ~{_tempo(prev)} (pace {_pace(prev / dist)}), estimada pelos seus treinos — "
                      f"em prova, descansado, costuma sair um pouco melhor.")
        if meta.get("tempo_alvo"):
            h, m = (int(x) for x in meta["tempo_alvo"].split(":"))
            alvo_min = h * 60 + m
            dif = prev - alvo_min
            linhas.append(f"   Meta de {_tempo(alvo_min)} pede pace de {_pace(alvo_min / dist)}. "
                          + ("Você já está no ritmo! 🚀" if dif <= 0 else
                             f"Faltam ~{_tempo(dif)} — {dias // 7} semanas é tempo de sobra para isso com consistência."
                             if dif / alvo_min < 0.1 else
                             f"Faltam ~{_tempo(dif)}. É uma meta ousada: priorize consistência e o treino de ritmo semanal."))
    return linhas


def secao_metas(dados: dict, cfg: dict, hoje: date, tz) -> str:
    linhas = []
    for meta in cfg.get("metas", []):
        if meta.get("tipo") == "prova":
            linhas += secao_prova(meta, dados, hoje, tz)
            continue
        inicio = date.fromisoformat(meta["inicio"])
        prazo = date.fromisoformat(meta["prazo"])
        esporte = meta.get("esporte", "running")
        feito_km = sum(w["score"].get("distance_meter") or 0 for w in scored(dados["workouts"])
                       if (w.get("sport_name") or "").lower() == esporte
                       and inicio <= parse_dt(w["start"], tz).date() <= hoje) / 1000
        alvo = meta["distancia_km"]
        pct = min(feito_km / alvo * 100, 100)
        dias_total = max((prazo - inicio).days, 1)
        dias_passados = min(max((hoje - inicio).days, 0), dias_total)
        pct_esperado = dias_passados / dias_total * 100
        restante = max(alvo - feito_km, 0)
        semanas = max((prazo - hoje).days / 7, 1 / 7)

        linhas.append(f"🎯 {meta['nome']}: você já percorreu {feito_km:.1f} de {alvo:.0f} km — "
                      f"{pct:.1f}% da meta (prazo {prazo:%d/%m/%Y}).")
        if restante == 0:
            linhas.append("   🏆 Meta concluída! Hora de definir a próxima.")
            continue
        diferenca_km = feito_km - alvo * pct_esperado / 100
        if diferenca_km >= 0:
            linhas.append(f"   Você está {diferenca_km:.1f} km à frente do ritmo planejado. 🚀")
        else:
            linhas.append(f"   Você está {abs(diferenca_km):.1f} km atrás do ritmo planejado "
                          f"({pct_esperado:.0f}% do tempo já passou).")
        linhas.append(f"   Para chegar lá: {restante / semanas:.1f} km por semana até o prazo.")
    return "\n".join(linhas)


def rotina_do_dia(cfg: dict, dia: date) -> dict:
    """Rotina planejada para o dia: {"academia", "corrida", "futebol", "nota", "semana"}.
    Usa o plano da meia maratona (plano.py); fora dele, cfg["rotina"] ou cfg["plano_musculacao"]."""
    if cfg.get("usar_plano_prova", True):
        t = treino_do_dia(dia)
        if t is not None:
            return t
    chave = DIAS[dia.weekday()]
    rotina = cfg.get("rotina")
    if rotina is not None:
        return {k: v for k, v in (rotina.get(chave) or {}).items() if v}
    academia = cfg.get("plano_musculacao", {}).get(chave, "")
    return {"academia": academia} if academia else {}


def secao_treino_hoje(cfg: dict, hoje: date, rec: int | None) -> str:
    plano = rotina_do_dia(cfg, hoje)
    semana = f" (semana {plano['semana']} de 32)" if plano.get("semana") else ""
    if not any(plano.get(k) for k in ("academia", "corrida", "futebol")):
        return (f"📅 Treino de hoje{semana}: " + (plano.get("nota") or
                "descanso no seu plano. Aproveite para mobilidade, hidratação e para dormir bem."))
    linhas = [f"📅 Treino de hoje{semana}:"]
    if plano.get("corrida"):
        detalhe = plano.get("corrida_detalhe") or []
        linhas.append(f"   • Corrida: {plano['corrida']}" + (":" if detalhe else "."))
        linhas += [f"     – {d}." for d in detalhe]
    if plano.get("academia"):
        linhas.append(f"   • Academia: {plano['academia']}.")
    if plano.get("futebol"):
        linhas.append(f"   • {plano['futebol'][0].upper() + plano['futebol'][1:]}.")
    if plano.get("nota"):
        linhas.append(f"   Dica: {plano['nota']}")
    if rec is not None and rec < 34:
        linhas.append("   ⚠️ Recuperação baixa: faça a versão leve (menos carga, corrida só em ritmo de conversa) "
                      "ou troque por descanso.")
    elif rec is not None and rec < 67:
        linhas.append("   Recuperação moderada: mantenha o plano, mas sem ir ao limite.")
    return "\n".join(linhas)


def secao_recomendacao(rec: int | None) -> str:
    if rec is None:
        return ""
    if rec >= 67:
        return ("💡 Recomendação: corpo pronto para carga alta. Bom dia para um treino intervalado, "
                "longão ou musculação pesada (alvo de esforço 14–18).")
    if rec >= 34:
        return ("💡 Recomendação: recuperação moderada. Treine, mas sem ir ao limite — rodagem leve ou "
                "musculação com volume normal (alvo de esforço 10–14).")
    return ("💡 Recomendação: seu corpo pede descanso. Prefira caminhada, mobilidade ou um treino "
            "bem leve (esforço abaixo de 10) e priorize o sono hoje.")


def montar_mensagem(dados: dict, cfg: dict, historico_peso: dict, hoje: date, tendencia: str = "") -> str:
    tz = ZoneInfo(cfg.get("fuso_horario", "America/Sao_Paulo"))
    nome = cfg.get("nome") or dados.get("profile", {}).get("first_name", "")
    rec_txt, rec = secao_recuperacao(dados, tz)
    # Prova e tendência dos últimos 7 dias só no dia do resumo semanal (padrão: domingo).
    resumo_semanal = DIAS[hoje.weekday()] == cfg.get("dia_resumo_semanal", "dom")
    partes = [
        f"Bom dia{', ' + nome if nome else ''}! ☀️ Seu resumo de ontem e o plano de hoje, {DIAS_LONGOS[hoje.weekday()]} {hoje:%d/%m}:",
        secao_ontem(dados, cfg, hoje, tz),
        secao_sono(dados, cfg, tz),
        rec_txt,
        secao_peso(dados, historico_peso, hoje, tz) if cfg.get("mostrar_peso", True) else "",
        secao_treino_hoje(cfg, hoje, rec),
        secao_metas(dados, cfg, hoje, tz) if resumo_semanal else "",
        tendencia if resumo_semanal else "",
        secao_recomendacao(rec),
    ]
    texto = "\n\n".join(p for p in partes if p)
    return re.sub(r"(\d)\.(\d)", r"\1,\2", texto)  # decimais no padrão brasileiro
