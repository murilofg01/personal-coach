"""Entrega da mensagem: Telegram e/ou e-mail. Credenciais vêm de variáveis de ambiente."""
from __future__ import annotations

import json
import os
import smtplib
import urllib.parse
import urllib.request
from email.message import EmailMessage


def enviar_telegram(texto: str) -> None:
    token, chat_id = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": texto}).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=30) as r:
        if not json.loads(r.read()).get("ok"):
            raise RuntimeError("Telegram recusou a mensagem")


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
