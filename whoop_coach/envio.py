"""Entrega da mensagem: Telegram e/ou e-mail. Credenciais vêm de variáveis de ambiente."""
from __future__ import annotations

import json
import os
import smtplib
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage


def enviar_telegram(texto: str, tentativas: int = 4) -> None:
    """Envia ao Telegram; se a rede falhar no caminho, tenta de novo (2, 4 e 8 s depois)."""
    token, chat_id = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": texto}).encode()
    for i in range(tentativas):
        try:
            with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=30) as r:
                if not json.loads(r.read()).get("ok"):
                    raise RuntimeError("Telegram recusou a mensagem")
            return
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500 or i == tentativas - 1:  # erro na mensagem: não adianta repetir
                raise RuntimeError(f"Telegram recusou a mensagem (HTTP {e.code})") from None
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if i == tentativas - 1:
                raise RuntimeError(f"Sem conexão com o Telegram ({type(e).__name__})") from None
        time.sleep(2 ** (i + 1))


def enviar_email(texto: str, assunto: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = assunto
    msg["From"] = os.environ["EMAIL_REMETENTE"]
    msg["To"] = os.environ.get("EMAIL_DESTINO", os.environ["EMAIL_REMETENTE"])
    msg.set_content(texto)
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    with smtplib.SMTP_SSL(host, int(os.environ.get("SMTP_PORT", "465"))) as s:
        s.login(os.environ["EMAIL_REMETENTE"], os.environ["EMAIL_SENHA_APP"])
        s.send_message(msg)


def enviar(texto: str, canais: list[str], assunto: str) -> None:
    for canal in canais:
        if canal == "telegram":
            enviar_telegram(texto)
        elif canal == "email":
            enviar_email(texto, assunto)
        print(f"Enviado por {canal}.")
