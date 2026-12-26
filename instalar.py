"""Instalador do Whoop Coach: rode uma vez e responda às perguntas.

    python3 instalar.py        (Windows: python instalar.py)

Ele faz tudo: salva suas informações, conecta a Whoop e o Telegram, envia uma mensagem
de teste e agenda o envio diário. Pode rodar de novo quando quiser mudar algo:
Enter mantém o valor atual.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
CONFIG = RAIZ / "config.json"
ENV = RAIZ / ".env"
MARCA = "# whoop-coach"
DIAS = [("seg", "segunda"), ("ter", "terça"), ("qua", "quarta"), ("qui", "quinta"),
        ("sex", "sexta"), ("sab", "sábado"), ("dom", "domingo")]


# ---------- utilidades de terminal ----------
def titulo(t: str) -> None:
    print(f"\n{'=' * 60}\n {t}\n{'=' * 60}")


def pergunta(texto: str, atual: str = "", validar=None) -> str:
    sufixo = f" [{atual}]" if atual else ""
    while True:
        r = input(f"{texto}{sufixo}: ").strip() or atual
        if validar is None:
            return r
        erro = validar(r)
        if not erro:
            return r
        print(f"  ✗ {erro}")


def segredo(texto: str, atual: str = "") -> str:
    aviso = " [Enter mantém o atual]" if atual else ""
    while True:
        r = input(f"{texto}{aviso}: ").strip() or atual
        if r:
            return r
        print("  ✗ Esse campo é obrigatório.")


def sim(texto: str, padrao: bool = True) -> bool:
    r = input(f"{texto} [{'S/n' if padrao else 's/N'}]: ").strip().lower()
    return padrao if not r else r.startswith("s")


def v_hora(h: str) -> str | None:
    try:
        hh, mm = h.split(":")
        assert 0 <= int(hh) < 24 and 0 <= int(mm) < 60
    except Exception:
        return "use o formato HH:MM, ex.: 06:30"


def hora_fmt(h: str) -> str:
    hh, mm = h.split(":")
    return f"{int(hh):02d}:{int(mm):02d}"


def v_km(k: str) -> str | None:
    try:
        assert float(k.replace(",", ".")) > 0
    except Exception:
        return "digite só o número, ex.: 21.1"


def v_data(d: str) -> str | None:
    try:
        date.fromisoformat(d)
    except ValueError:
        return "use o formato AAAA-MM-DD, ex.: 2027-05-29"


def v_tempo(t: str) -> str | None:
    if not t:
        return None
    try:
        h, m = t.split(":")
        int(h), int(m)
    except Exception:
        return "use H:MM (ex.: 1:55) ou deixe vazio"


def ler_env() -> dict:
    if not ENV.exists():
        return {}
    pares = (l.split("=", 1) for l in ENV.read_text(encoding="utf-8").splitlines() if "=" in l and not l.startswith("#"))
    return {k.strip(): v.strip() for k, v in pares}


def salvar_env(env: dict) -> None:
    linhas = ["# Credenciais do Whoop Coach. NÃO compartilhe este arquivo."]
    linhas += [f"{k}={v}" for k, v in env.items() if v]
    ENV.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    try:
        ENV.chmod(0o600)
    except OSError:
        pass


def telegram(token: str, metodo: str, **params) -> dict:
    url = f"https://api.telegram.org/bot{token}/{metodo}"
    data = urllib.parse.urlencode(params).encode() if params else None
    with urllib.request.urlopen(url, data=data, timeout=30) as r:
        return json.loads(r.read())


# ---------- etapas ----------
def etapa_pessoal(cfg: dict) -> None:
    titulo("1/5  Suas informações")
    cfg["nome"] = pergunta("Seu nome (como quer ser chamado)", cfg.get("nome", ""))
    cfg["horario_acordar"] = hora_fmt(pergunta("Que horas você costuma acordar? (HH:MM)", cfg.get("horario_acordar", "06:30"), v_hora))
    cfg["horario_envio"] = hora_fmt(pergunta("Que horas quer receber a mensagem? (HH:MM)", cfg.get("horario_envio", "07:30"), v_hora))
    cfg.setdefault("fuso_horario", "America/Sao_Paulo")

    print("\nO que você treina na musculação em cada dia? (ex.: bíceps e costas)")
    print("Deixe vazio nos dias sem musculação. Grupos reconhecidos: peito, costas, bíceps, tríceps,")
    print("ombros, pernas, quadríceps, posterior, glúteos, panturrilha, core.")
    plano = cfg.get("plano_musculacao", {})
    novo = {}
    for chave, nome in DIAS:
        r = pergunta(f"  {nome}", plano.get(chave, ""))
        if r and r != "-":
            novo[chave] = r
    cfg["plano_musculacao"] = novo

    print("\nSua prova:")
    meta = next((m for m in cfg.get("metas", []) if m.get("tipo") == "prova"), {})
    meta = {
        "tipo": "prova",
        "nome": pergunta("  Nome da prova", meta.get("nome", "Meia Maratona do Rio (21 km)")),
        "distancia_km": float(pergunta("  Distância em km", str(meta.get("distancia_km", 21.1)), v_km).replace(",", ".")),
        "data": pergunta("  Data (AAAA-MM-DD)", meta.get("data", "2027-05-29"), v_data),
        "tempo_alvo": pergunta("  Tempo que você quer fazer (H:MM, ou Enter para nenhum)", meta.get("tempo_alvo", ""), v_tempo),
    }
    cfg["metas"] = [meta]


def etapa_whoop(env: dict) -> None:
    titulo("2/5  Conectar a Whoop")
    if env.get("WHOOP_CLIENT_ID") and not sim("A Whoop já está configurada. Quer trocar as chaves?", False):
        return
    print("""Vou abrir o site de desenvolvedores da Whoop. Lá:
  1. Entre com o MESMO login do app Whoop.
  2. Clique em "Create App" (se pedir, crie um "Team" antes, com qualquer nome).
  3. Nome: Whoop Coach
  4. Marque TODOS estes escopos:
       read:recovery  read:cycles  read:workout  read:sleep
       read:profile   read:body_measurement   offline
  5. Em Redirect URIs, cole exatamente:  http://localhost:8080/callback
  6. Salve e copie o Client ID e o Client Secret.""")
    input("\nPressione Enter para abrir o site...")
    webbrowser.open("https://developer-dashboard.whoop.com")
    env["WHOOP_CLIENT_ID"] = segredo("Cole o Client ID", env.get("WHOOP_CLIENT_ID", ""))
    env["WHOOP_CLIENT_SECRET"] = segredo("Cole o Client Secret", env.get("WHOOP_CLIENT_SECRET", ""))


def etapa_telegram(env: dict, cfg: dict) -> None:
    titulo("3/5  Receber pelo Telegram")
    if env.get("TELEGRAM_BOT_TOKEN") and env.get("TELEGRAM_CHAT_ID") and not sim("O Telegram já está configurado. Quer trocar?", False):
        return
    print("""Vamos criar o seu robô pessoal no Telegram (leva 1 minuto):
  1. No Telegram, procure por  @BotFather  e abra a conversa.
  2. Envie  /newbot
  3. Escolha um nome (ex.: Meu Coach Whoop) e um usuário terminado em "bot" (ex.: murilo_coach_bot).
  4. O BotFather responde com um token parecido com  123456789:ABCdef...""")
    while True:
        token = segredo("Cole o token do bot", env.get("TELEGRAM_BOT_TOKEN", ""))
        try:
            nome_bot = telegram(token, "getMe")["result"]["username"]
            break
        except Exception:
            print("  ✗ Token não reconhecido pelo Telegram. Confira e cole de novo.")
            env.pop("TELEGRAM_BOT_TOKEN", None)
    env["TELEGRAM_BOT_TOKEN"] = token
    print(f"\n✓ Robô @{nome_bot} encontrado. Agora abra a conversa com ele no Telegram e envie qualquer mensagem (ex.: oi).")
    print("Aguardando a sua mensagem...", end="", flush=True)
    for _ in range(60):
        try:
            updates = telegram(token, "getUpdates").get("result", [])
        except Exception:
            updates = []
        chats = [u["message"]["chat"]["id"] for u in updates if "message" in u]
        if chats:
            env["TELEGRAM_CHAT_ID"] = str(chats[-1])
            print(" recebida! ✓")
            break
        print(".", end="", flush=True)
        time.sleep(5)
    else:
        print("\n  ✗ Não recebi a mensagem em 5 minutos. Rode o instalador de novo quando quiser.")
        sys.exit(1)
    cfg["canais"] = ["telegram"]


def etapa_ia(env: dict, cfg: dict) -> None:
    titulo("4/5  Mensagens escritas por IA (opcional)")
    print("Com a IA, a mensagem fica no tom de um treinador pessoal (custa ~US$ 0,50–1 por mês na sua conta Anthropic).")
    ativar = sim("Quer ativar?", cfg.get("ia", {}).get("ativada", False))
    cfg["ia"] = {**cfg.get("ia", {}), "ativada": ativar}
    if not ativar:
        return
    try:
        import anthropic  # noqa: F401
    except ImportError:
        print("Instalando a biblioteca 'anthropic'...")
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "anthropic"], check=False)
    if shutil.which("ant") and sim("Você já fez 'ant auth login' neste computador?", False):
        return
    print("Crie uma chave em https://platform.claude.com/settings/keys (conta do Claude Console).")
    env["ANTHROPIC_API_KEY"] = segredo("Cole a chave da API", env.get("ANTHROPIC_API_KEY", ""))


def etapa_conectar_e_testar(env: dict) -> None:
    titulo("5/5  Conectar e testar")
    os.environ.update({k: v for k, v in env.items() if v})
    sys.path.insert(0, str(RAIZ))
    from whoop_coach.whoop_api import WhoopClient

    (RAIZ / "dados").mkdir(exist_ok=True)
    tokens = RAIZ / "dados" / "tokens.json"
    if not tokens.exists() or sim("Quer autorizar a Whoop de novo?", False):
        print("O navegador vai abrir a página da Whoop: clique em Autorizar / Allow.")
        WhoopClient(env["WHOOP_CLIENT_ID"], env["WHOOP_CLIENT_SECRET"],
                    "http://localhost:8080/callback", tokens).login()

    print("\nGerando a mensagem de hoje com os seus dados reais e enviando ao Telegram...")
    r = subprocess.run([sys.executable, str(RAIZ / "rodar.py")])
    if r.returncode != 0:
        print("✗ O teste falhou. Veja o erro em dados/log.txt e mande para o Claude corrigir.")
        sys.exit(1)
    print("✓ Mensagem enviada! Confira o Telegram.")


def agendar_mac(hh: int, mm: int, py: str, script: str) -> bool:
    """launchd: o agendador nativo do macOS. Se o Mac estiver dormindo no horário,
    a tarefa roda assim que ele acordar (o cron simplesmente perderia o envio)."""
    import plistlib
    rotulo = "com.whoopcoach.diario"
    destino = Path.home() / "Library" / "LaunchAgents" / f"{rotulo}.plist"
    destino.parent.mkdir(parents=True, exist_ok=True)
    plist = {
        "Label": rotulo,
        "ProgramArguments": [py, script],
        "WorkingDirectory": str(RAIZ),
        "StartCalendarInterval": {"Hour": hh, "Minute": mm},
        "StandardOutPath": str(RAIZ / "dados" / "launchd.log"),
        "StandardErrorPath": str(RAIZ / "dados" / "launchd.log"),
    }
    destino.write_bytes(plistlib.dumps(plist))
    dominio = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", dominio, str(destino)], capture_output=True)  # remove versão antiga
    ok = subprocess.run(["launchctl", "bootstrap", dominio, str(destino)], capture_output=True).returncode == 0
    # Remove o agendamento antigo via cron, se existir de uma instalação anterior.
    atual = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
    if MARCA in atual:
        resto = [l for l in atual.splitlines() if MARCA not in l]
        subprocess.run(["crontab", "-"], input="\n".join(resto) + "\n", text=True)
    return ok


def pasta_protegida_mac() -> str | None:
    """O macOS bloqueia tarefas automáticas nessas pastas sem permissão especial."""
    for nome in ("Documents", "Desktop", "Downloads"):
        try:
            RAIZ.relative_to(Path.home() / nome)
            return nome
        except ValueError:
            pass
    return None


def etapa_agendar(cfg: dict) -> None:
    hh, mm = (int(x) for x in cfg["horario_envio"].split(":"))
    py, script = sys.executable, str(RAIZ / "rodar.py")
    sistema = platform.system()
    if sistema == "Windows":
        sem_janela = Path(py).with_name("pythonw.exe")  # roda sem abrir janela do terminal
        if sem_janela.exists():
            py = str(sem_janela)
        cmd = ["schtasks", "/Create", "/F", "/SC", "DAILY", "/TN", "WhoopCoach",
               "/TR", f'"{py}" "{script}"', "/ST", f"{hh:02d}:{mm:02d}"]
        ok = subprocess.run(cmd, capture_output=True, text=True).returncode == 0
    elif sistema == "Darwin":
        protegida = pasta_protegida_mac()
        if protegida:
            print(f"\n⚠️  Esta pasta está dentro de '{protegida}', onde o macOS bloqueia tarefas automáticas.")
            print(f"   Mova a pasta para {Path.home() / 'whoop-coach'} e rode o instalador de novo.")
            return
        ok = agendar_mac(hh, mm, py, script)
    else:
        atual = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
        linhas = [l for l in atual.splitlines() if MARCA not in l]
        linhas.append(f'{mm} {hh} * * * "{py}" "{script}" {MARCA}')
        ok = subprocess.run(["crontab", "-"], input="\n".join(linhas) + "\n", text=True).returncode == 0
    if ok:
        print(f"\n✓ Agendado: todo dia às {cfg['horario_envio']} você recebe o resumo no Telegram.")
        if sistema == "Darwin":
            print("  Se o Mac estiver dormindo nesse horário, a mensagem sai assim que ele acordar.")
        else:
            print("  O computador precisa estar ligado (e não em suspensão) nesse horário.")
    else:
        print("✗ Não consegui agendar automaticamente. Mande esta mensagem para o Claude.")


def main() -> None:
    if sys.version_info < (3, 9):
        sys.exit("Este programa precisa do Python 3.9 ou mais novo: https://www.python.org/downloads")
    print("Bem-vindo ao instalador do Whoop Coach! Enter mantém o valor entre colchetes.")
    cfg = json.loads((CONFIG if CONFIG.exists() else RAIZ / "config.example.json").read_text(encoding="utf-8"))
    env = ler_env()

    etapa_pessoal(cfg)
    etapa_whoop(env)
    etapa_telegram(env, cfg)
    etapa_ia(env, cfg)
    CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    salvar_env(env)
    print(f"\n✓ Informações salvas em {CONFIG.name} e .env")

    etapa_conectar_e_testar(env)
    etapa_agendar(cfg)
    print("\nTudo pronto! 🎉  Para mudar qualquer coisa depois, é só rodar o instalador de novo.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInstalação cancelada. Rode de novo quando quiser.")
