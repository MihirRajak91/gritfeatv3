import smtplib
from email.message import EmailMessage

from app.settings import settings


class EmailService:
    def send(self, to_email: str, subject: str, body: str):
        if settings.EMAIL_PROVIDER == "sendgrid":
            # TODO: send via SendGrid
            return True
        elif settings.EMAIL_PROVIDER == "ses":
            # TODO: send via SES
            return True
        elif settings.EMAIL_PROVIDER == "smtp":
            return self._send_via_smtp(to_email, subject, body)
        return False

    def _send_via_smtp(self, to_email: str, subject: str, body: str) -> bool:
        if not all(
            [
                settings.SMTP_HOST,
                settings.SMTP_PORT,
                settings.SMTP_USERNAME,
                settings.SMTP_PASSWORD,
            ]
        ):
            return False

        message = EmailMessage()
        message["From"] = f"{settings.EMAIL_FROM_NAME} <{settings.EMAIL_FROM_ADDRESS}>"
        message["To"] = to_email
        message["Subject"] = subject
        message.set_content(body)

        try:
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as smtp:
                if settings.SMTP_USE_TLS:
                    smtp.starttls()
                smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
                smtp.send_message(message)
            return True
        except smtplib.SMTPException:
            return False
