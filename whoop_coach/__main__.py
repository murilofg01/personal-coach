"""Uso:
  python -m whoop_coach login                 # autoriza a Whoop (uma vez)
  python -m whoop_coach hoje                  # mostra a mensagem de hoje
  python -m whoop_coach hoje --enviar         # mostra e envia (Telegram/e-mail)
  python -m whoop_coach hoje --peso 78.4      # registra o peso de hoje manualmente
  python -m whoop_coach treino "bíceps e costas"            # anota o que treinou ontem
  python -m whoop_coach semana --enviar       # resumo semanal com tendências
  python -m whoop_coach hoje --demo           # testa com dados de exemplo
  python -m whoop_coach auto                  # rodada da nuvem: resumo da manhã (1x por dia) + avisos de treino
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .envio import enviar
from .ia import reescrever
from .mensagem import montar_mensagem
from .semana import montar_semana, secao_tendencia
from .strava_api import StravaClient
from .whoop_api import WhoopClient

RAIZ = Path(os.environ.get("WHOOP_COACH_DIR", Path(__file__).resolve().parent.parent))
CONFIG = RAIZ / "config.json"
DADOS = RAIZ / "dados"


def carregar_env() -> None:
    """Lê as credenciais salvas pelo instalador em .env (variáveis já definidas têm prioridade)."""
    arq = RAIZ / ".env"
    if not arq.exists():
        return
    for linha in arq.read_text(encoding="utf-8").splitlines():
        if "=" in linha and not linha.lstrip().startswith("#"):
            k, v = linha.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


carregar_env()


def carregar_config() -> dict:
    arq = CONFIG if CONFIG.exists() else RAIZ / "config.example.json"
    return json.loads(arq.read_text(encoding="utf-8"))


def ler_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def salvar_json(p: Path, d: dict) -> None:
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")


def cliente() -> WhoopClient:
    DADOS.mkdir(exist_ok=True)
    return WhoopClient(os.environ["WHOOP_CLIENT_ID"], os.environ["WHOOP_CLIENT_SECRET"],
                       os.environ.get("WHOOP_REDIRECT_URI", "http://localhost:8080/callback"),
                       DADOS / "tokens.json")


def cliente_strava() -> StravaClient | None:
    if not os.environ.get("STRAVA_CLIENT_ID"):
        return None
    DADOS.mkdir(exist_ok=True)
    return StravaClient(os.environ["STRAVA_CLIENT_ID"], os.environ["STRAVA_CLIENT_SECRET"],
                        os.environ.get("STRAVA_REDIRECT_URI", "http://localhost:8081/callback"),
                        DADOS / "strava_tokens.json")


def corridas_strava(hoje: date, tz) -> list[dict] | None:
    """Corridas de ontem vindas do Garmin pelo Strava; None se o Strava não estiver configurado."""
    st = cliente_strava()
    if not st or not st.tokens:
        return None
    try:
        return st.corridas(datetime.combine(hoje - timedelta(days=1), datetime.min.time(), tz),
                           datetime.combine(hoje, datetime.min.time(), tz))
    except Exception as e:  # o resumo da Whoop sai mesmo se o Strava falhar
        print(f"Aviso: não consegui ler o Strava ({e}).")
        return None


def corridas_garmin(hoje: date) -> list[dict] | None:
    """Corridas de ontem direto do Garmin Connect (Python 3.12 da pasta .venv); None se não configurado."""
    py = Path(os.environ.get("GARMIN_PYTHON") or RAIZ / ".venv" / "bin" / "python")
    tokens = DADOS / "garmin_tokens"
    if not py.exists() or not (os.environ.get("GARMIN_SENHA") or (tokens.exists() and any(tokens.iterdir()))):
        return None
    import subprocess
    r = subprocess.run([str(py), "-I", str(RAIZ / "whoop_coach" / "garmin_busca.py"), "corridas",
                        (hoje - timedelta(days=1)).isoformat()], capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        print(f"Aviso: não consegui ler o Garmin ({(r.stderr or r.stdout).strip().splitlines()[-1:]}).")
        return None
    return json.loads(r.stdout)


def carregar_dados(args, cfg: dict, hoje: date, dias: int) -> tuple[dict, dict]:
    tz = ZoneInfo(cfg.get("fuso_horario", "America/Sao_Paulo"))
    if args.demo:
        dados = json.loads((RAIZ / "exemplo" / "dados_demo.json").read_text(encoding="utf-8"))
        historico = {(hoje - timedelta(days=i)).isoformat(): p
                     for i, p in enumerate([78.45, 78.9, 78.7, 78.8, 79.0, 78.9, 79.1, 79.2])}
        return dados, historico

    desde = datetime.combine(hoje - timedelta(days=dias), datetime.min.time(), tz)
    # Metas de distância precisam dos treinos desde o início; provas precisam de 28 dias de histórico.
    inicio_metas = min([date.fromisoformat(m["inicio"]) for m in cfg.get("metas", []) if "inicio" in m]
                       + [hoje - timedelta(days=28)])
    dados = cliente().fetch_all(desde, datetime.combine(inicio_metas, datetime.min.time(), tz))
    try:
        strava = corridas_garmin(hoje)
    except Exception as e:  # o resumo da Whoop sai mesmo se o Garmin falhar
        print(f"Aviso: não consegui ler o Garmin ({e}).")
        strava = None
    if strava is None:
        strava = corridas_strava(hoje, tz)
    if strava is not None:
        dados["strava"] = strava
    salvar_json(DADOS / f"bruto_{hoje.isoformat()}.json", dados)

    # Histórico de peso: a Whoop só guarda o peso atual, então guardamos um por dia aqui.
    hist_path = DADOS / "peso.json"
    historico = ler_json(hist_path)
    peso = getattr(args, "peso", None) or (dados.get("body") or {}).get("weight_kilogram")
    if peso:
        historico[hoje.isoformat()] = round(float(peso), 2)
        salvar_json(hist_path, historico)
    return dados, historico


def dia_de_hoje(args, cfg: dict) -> date:
    tz = ZoneInfo(cfg.get("fuso_horario", "America/Sao_Paulo"))
    return date.fromisoformat(args.data) if args.data else datetime.now(tz).date()


def finalizar(texto: str, args, cfg: dict, tipo: str, assunto: str) -> None:
    if not args.sem_ia:
        texto = reescrever(texto, cfg, tipo)
    print(texto)
    if args.enviar:
        enviar(texto, cfg.get("canais", ["telegram"]), assunto)


def sincronizar_treinos_garmin() -> None:
    """Coloca as corridas dos próximos 7 dias no calendário do Garmin (treinos estruturados no relógio)."""
    py = Path(os.environ.get("GARMIN_PYTHON") or RAIZ / ".venv" / "bin" / "python")
    tokens = DADOS / "garmin_tokens"
    if not py.exists() or not (tokens.exists() and any(tokens.iterdir())):
        return
    import subprocess
    try:
        r = subprocess.run([str(py), "-I", str(RAIZ / "whoop_coach" / "garmin_treinos.py"), "sincronizar"],
                           capture_output=True, text=True, timeout=300)
        print((r.stdout or "").strip() or "Treinos do Garmin já em dia.")
        if r.returncode != 0:
            print(f"Aviso: não consegui mandar os treinos ao Garmin ({(r.stderr or '').strip().splitlines()[-1:]}).")
    except Exception as e:  # nunca impede o envio da mensagem
        print(f"Aviso: não consegui mandar os treinos ao Garmin ({e}).")


def cmd_pos_treino(args, cfg: dict) -> None:
    from .envio import enviar_telegram
    from .pos_treino import rodar
    tz = ZoneInfo(cfg.get("fuso_horario", "America/Sao_Paulo"))
    enviadas = rodar(cliente(), RAIZ, tz, (print if args.teste else enviar_telegram))
    if not args.teste:
        for t in enviadas:
            print("Enviado:\n" + t)


def cmd_hoje(args, cfg: dict) -> None:
    hoje = dia_de_hoje(args, cfg)
    dados, historico = carregar_dados(args, cfg, hoje, dias=15)
    cfg["anotacoes_treinos"] = ler_json(DADOS / "treinos.json")
    tendencia = secao_tendencia(dados, cfg, historico, hoje)
    texto = montar_mensagem(dados, cfg, historico, hoje, tendencia)
    finalizar(texto, args, cfg, "diário", f"Seu resumo Whoop – {hoje:%d/%m}")
    if args.enviar and not args.demo:
        sincronizar_treinos_garmin()


def recuperacao_pronta(tz, hoje: date) -> bool:
    """A Whoop já calculou a recuperação desta manhã (ou seja, a pessoa acordou e o sono foi processado)?"""
    agora = datetime.now(tz)
    recs = cliente()._collection("/v2/recovery", agora - timedelta(hours=20))
    return any(r.get("score_state") == "SCORED" and
               datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).astimezone(tz).date() == hoje for r in recs)


def cmd_auto(args, cfg: dict) -> None:
    """Uma rodada da nuvem, a cada poucos minutos.
    Resumo da manhã: uma vez por dia, a partir de horario_envio, assim que a recuperação da Whoop sai
    (no máximo até horario_limite_resumo, aí vai com o que tiver). Depois, os avisos de treino concluído."""
    from .envio import enviar_telegram
    tz = ZoneInfo(cfg.get("fuso_horario", "America/Sao_Paulo"))
    agora = datetime.now(tz)
    hoje = agora.date()
    ctrl_p = DADOS / "resumo.json"
    ctrl = ler_json(ctrl_p)
    erro = None
    hora = agora.strftime("%H:%M")
    if ctrl.get("ultimo") != hoje.isoformat() and cfg.get("horario_envio", "07:30") <= hora < "23:00":
        try:
            if hora >= cfg.get("horario_limite_resumo", "11:00") or recuperacao_pronta(tz, hoje):
                a = argparse.Namespace(data=None, demo=False, sem_ia=False, enviar=True, peso=None)
                cmd_hoje(a, cfg)
                ctrl["ultimo"] = hoje.isoformat()
                salvar_json(ctrl_p, ctrl)
        except Exception as e:
            erro = e
            if ctrl.get("alerta") != hoje.isoformat():  # avisa só uma vez por dia; as próximas rodadas tentam de novo
                ctrl["alerta"] = hoje.isoformat()
                salvar_json(ctrl_p, ctrl)
                try:
                    enviar_telegram("⚠️ Whoop Coach: não consegui gerar o resumo de hoje ainda. "
                                    "Vou tentar de novo nas próximas rodadas.")
                except Exception:
                    pass
    cmd_pos_treino(argparse.Namespace(teste=False), cfg)
    if erro:
        raise erro


def cmd_semana(args, cfg: dict) -> None:
    hoje = dia_de_hoje(args, cfg)
    dados, historico = carregar_dados(args, cfg, hoje, dias=15)
    if not args.demo:
        historico = ler_json(DADOS / "peso.json")
    texto = montar_semana(dados, cfg, historico, hoje)
    finalizar(texto, args, cfg, "semanal", f"Sua semana Whoop – até {hoje:%d/%m}")


def cmd_treino(args, cfg: dict) -> None:
    tz = ZoneInfo(cfg.get("fuso_horario", "America/Sao_Paulo"))
    dia = date.fromisoformat(args.data) if args.data else datetime.now(tz).date() - timedelta(days=1)
    path = DADOS / "treinos.json"
    anot = ler_json(path)
    anot[dia.isoformat()] = args.grupos
    salvar_json(path, anot)
    print(f"Anotado: {dia:%d/%m} → {args.grupos}")


def main() -> None:
    p = argparse.ArgumentParser(prog="whoop_coach")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login")
    sub.add_parser("strava-login")
    sub.add_parser("garmin-treinos")
    sub.add_parser("auto")
    pt = sub.add_parser("pos-treino")
    pt.add_argument("--teste", action="store_true", help="mostra a mensagem do último treino, sem enviar")
    for nome in ("hoje", "semana"):
        h = sub.add_parser(nome)
        h.add_argument("--enviar", action="store_true")
        h.add_argument("--demo", action="store_true")
        h.add_argument("--sem-ia", action="store_true", help="não reescreve com IA")
        h.add_argument("--data", help="AAAA-MM-DD (padrão: hoje)")
        if nome == "hoje":
            h.add_argument("--peso", type=float)
    t = sub.add_parser("treino")
    t.add_argument("grupos", help='ex.: "bíceps e costas"')
    t.add_argument("--data", help="AAAA-MM-DD (padrão: ontem)")
    args = p.parse_args()
    cfg = carregar_config()

    if args.cmd == "login":
        cliente().login()
    elif args.cmd == "auto":
        cmd_auto(args, cfg)
    elif args.cmd == "pos-treino":
        cmd_pos_treino(args, cfg)
    elif args.cmd == "garmin-treinos":
        sincronizar_treinos_garmin()
    elif args.cmd == "strava-login":
        st = cliente_strava()
        if not st:
            raise SystemExit("Coloque STRAVA_CLIENT_ID e STRAVA_CLIENT_SECRET no arquivo .env primeiro.")
        st.login()
    elif args.cmd == "hoje":
        cmd_hoje(args, cfg)
    elif args.cmd == "semana":
        cmd_semana(args, cfg)
    else:
        cmd_treino(args, cfg)


if __name__ == "__main__":
    main()
