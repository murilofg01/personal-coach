"""Chamado pelo agendador todo dia: gera e envia a mensagem, registrando tudo em dados/log.txt."""
import sys
import traceback
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
(RAIZ / "dados").mkdir(exist_ok=True)

falhou = False
with open(RAIZ / "dados" / "log.txt", "a", encoding="utf-8") as log:
    sys.stdout = sys.stderr = log
    print(f"\n===== {datetime.now():%d/%m/%Y %H:%M} =====")
    try:
        from whoop_coach.__main__ import main
        sys.argv = ["whoop_coach", "hoje", "--enviar"] + sys.argv[1:]
        main()
    except Exception:
        traceback.print_exc()
        # Avisa no Telegram que algo falhou, para o problema não passar despercebido.
        try:
            from whoop_coach.envio import enviar_telegram
            enviar_telegram("⚠️ Whoop Coach: não consegui gerar o resumo de hoje. Veja dados/log.txt no computador.")
        except Exception:
            pass
        falhou = True
    finally:
        sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__

if falhou:
    print("Falhou: veja dados/log.txt", file=sys.stderr)
    sys.exit(1)
