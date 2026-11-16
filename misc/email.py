from email.message import EmailMessage
from html import escape
from pathlib import Path
import smtplib
import ssl
from threading import Thread

from misc import config, logging

settings = config.config
email_enabled = settings["email"]["enabled"]
smtp = settings["email"]["smtp"]
subjects = settings["email"].get("subjects", {})
base_url = settings["app"]["baseURL"].rstrip("/")
verify_template = (Path(__file__).with_name("templates") / "emailVerify.html").read_text(encoding="utf-8")


def send_email(recipient: str, subject: str, body: str, html: str | None = None):
    if not email_enabled:
        return

    message = EmailMessage()
    message["From"] = smtp["senderEmail"]
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    if html:
        message.add_alternative(html, subtype="html")

    host, port = smtp["host"], smtp["port"]
    context = ssl.create_default_context()
    try:
        if port == 587:
            with smtplib.SMTP(host, port, timeout=10) as server:
                server.starttls(context=context)
                server.login(smtp["username"], smtp["password"])
                server.send_message(message)
        else:
            with smtplib.SMTP_SSL(host, port, context=context, timeout=10) as server:
                server.login(smtp["username"], smtp["password"])
                server.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        logging.log(f"Email delivery failed ({type(error).__name__})", "error")


def send_verify_email(recipient: str, token: str):
    url = f"{base_url}/verify-email/{token}"
    html = verify_template.replace("{{URL}}", escape(url, quote=True))
    title = subjects.get("verifyEmail", "Verify your TravelTime account")
    Thread(target=send_email, args=(recipient, title, f"Verify your account: {url}", html), daemon=True).start()


def send_password_reset_email(recipient: str, token: str):
    title = subjects.get("resetPassword", "Reset your TravelTime password")
    body = f"Your password reset token is {token}. It expires in 30 minutes."
    Thread(target=send_email, args=(recipient, title, body), daemon=True).start()
