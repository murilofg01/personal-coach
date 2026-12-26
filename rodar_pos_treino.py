"""Chamado pelo agendador a cada 15 min: avisa no Telegram os treinos que acabaram de terminar."""
import sys
import traceback
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
(RAIZ / "dados").mkdir(exist_ok=True)

with open(RAIZ / "dados" / "pos_treino.log", "a", encoding="utf-8") as log:
    sys.stdout = sys.stderr = log
    try:
        from whoop_coach.__main__ import main
        sys.argv = ["whoop_coach", "pos-treino"]
        main()
    except Exception:
        print(f"\n===== {datetime.now():%d/%m/%Y %H:%M} =====")
        traceback.print_exc()
    finally:
        sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
