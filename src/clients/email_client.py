import os
import re
import ssl
import smtplib
import logging
import yaml
from pathlib import Path
from email.utils import parseaddr
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from typing import Optional, List, Dict, Any

from src.utils.config import GMAIL_USER, GMAIL_APP_PASSWORD, CV_PATH

logger = logging.getLogger(__name__)

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MB
_EMAIL_RE = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
_CTRL_WS_RE = re.compile(r"[\r\n\x00]+")


def _is_safe_email(addr: str) -> bool:
    """CRLF/header injection riskine karşı sıkı e-posta doğrulaması yapar."""
    if not addr or not isinstance(addr, str):
        return False
    if len(addr) > 254 or any(c in addr for c in ("\r", "\n", "\x00")):
        return False
    if addr != addr.strip() or any(c.isspace() for c in addr):
        return False
    _, parsed = parseaddr(addr)
    if parsed != addr:
        return False
    return bool(_EMAIL_RE.match(parsed))


def _sanitize_header_value(val: str, max_len: int = 200) -> str:
    """E-posta başlıklarından CRLF/kontrol karakterlerini temizler."""
    cleaned = _CTRL_WS_RE.sub(" ", str(val or ""))
    cleaned = " ".join(cleaned.split())
    return cleaned[:max_len]


def _load_sender_name() -> str:
    """cv_profile.yaml (yoksa example) dosyasından gönderici adını okur."""
    for p in (Path("cv_profile.yaml"), Path("cv_profile.example.yaml")):
        if p.exists():
            try:
                data = yaml.safe_load(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    name = data.get("personal_info", {}).get("full_name")
                    if name and str(name).strip():
                        return _sanitize_header_value(str(name), 80)
            except Exception as e:
                logger.debug(f"Gönderici adı okunamadı ({p}): {e}")
    return "Applicant"

# Yaygın İK / Kariyer e-posta filtreleri
HR_KEYWORDS = ["ik", "hr", "kariyer", "career", "job", "apply", "talent", "recruitment", "basvuru"]
EXCLUDED_DOMAINS = ["example.com", "w3.org", "schema.org", "github.com", "sentry.io"]


def extract_emails(text: str) -> List[str]:
    """
    İlan metninden veya HTML içerikten geçerli e-posta adreslerini ayıklar.
    İK ve başvuru odaklı e-postaları önceliklendirir.
    """
    if not text:
        return []

    # Standart e-posta regex kalıbı
    pattern = r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+'
    found = re.findall(pattern, text)

    valid_emails = []
    for email in set(found):
        email_clean = email.strip(".,;:()[]{}<>\"'").lower()
        if not email_clean or "@" not in email_clean:
            continue

        domain = email_clean.split("@")[-1]
        if any(exc in domain for exc in EXCLUDED_DOMAINS):
            continue

        # Uzantı kontrolü (resim/kod uzantısı olmasın: örn .png, .jpg)
        if any(email_clean.endswith(ext) for ext in [".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"]):
            continue

        valid_emails.append(email_clean)

    # İK anahtar kelimelerini içerenleri en başa al
    def sort_key(e: str):
        prefix = e.split("@")[0]
        return 0 if any(k in prefix for k in HR_KEYWORDS) else 1

    valid_emails.sort(key=sort_key)
    return valid_emails


class EmailClient:
    """
    Gmail SMTP üzerinden profesyonel iş başvurusu gönderici istemcisi.
    """

    def __init__(
        self,
        user: Optional[str] = None,
        app_password: Optional[str] = None,
        cv_path: Optional[Path] = None,
        smtp_host: str = "smtp.gmail.com",
        smtp_port: int = 465
    ):
        self.user = user or GMAIL_USER
        self.app_password = app_password or GMAIL_APP_PASSWORD
        self.cv_path = cv_path or CV_PATH
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port

    def is_configured(self) -> bool:
        """Kullanıcı adı ve şifrenin tanımlı olup olmadığını kontrol eder."""
        return bool(self.user and self.app_password and len(self.app_password.replace(" ", "")) >= 16)

    def send_application(
        self,
        to_email: str,
        subject: str,
        body: str,
        attachment_path: Optional[Path] = None,
        dry_run: bool = False
    ) -> Dict[str, Any]:
        """
        Kişiselleştirilmiş başvuru e-postasını ve ekteki PDF CV'yi gönderir.
        dry_run=True ise ağ çağrısı yapmadan başarılı döner.
        """
        if not _is_safe_email(to_email):
            return {"success": False, "reason": f"Geçersiz alıcı e-posta adresi: {to_email}"}

        clean_subject = _sanitize_header_value(subject, max_len=200)
        if not clean_subject:
            return {"success": False, "reason": "E-posta konusu boş olamaz."}

        # Dosya eki doğrulaması (yalnızca PDF ve <= 10 MB)
        target_cv = Path(attachment_path) if attachment_path is not None else Path(self.cv_path)
        if not dry_run or attachment_path is not None:
            resolved_cv = target_cv.resolve()
            if not resolved_cv.is_file():
                return {"success": False, "reason": f"CV dosyası bulunamadı: {target_cv}"}
            if resolved_cv.suffix.lower() != ".pdf":
                return {"success": False, "reason": f"Güvenlik: Yalnızca PDF eklerine izin verilir ({resolved_cv.name})."}
            if resolved_cv.stat().st_size > MAX_ATTACHMENT_BYTES:
                return {"success": False, "reason": "Güvenlik: CV dosyası 10 MB sınırını aşıyor."}
            target_cv = resolved_cv

        if dry_run:
            logger.info(f"[DRY-RUN] E-posta gönderimi simüle edildi: {to_email} | Konu: {clean_subject}")
            return {"success": True, "dry_run": True, "message": f"[DRY-RUN] {to_email} adresine e-posta hazırlandı ancak gönderilmedi."}

        if not self.is_configured():
            return {
                "success": False,
                "reason": "GMAIL_APP_PASSWORD tanımlanmamış. Lütfen .env dosyasına Gmail Uygulama Şifrenizi ekleyin."
            }

        sender_name = _load_sender_name()
        safe_ascii_name = re.sub(r"[^A-Za-z0-9_-]", "_", sender_name).strip("_")
        attach_filename = f"CV_{safe_ascii_name}.pdf" if safe_ascii_name else "CV.pdf"

        msg = MIMEMultipart()
        msg["From"] = f"{sender_name} <{_sanitize_header_value(self.user, 254)}>"
        msg["To"] = to_email
        msg["Subject"] = clean_subject

        # E-posta gövdesi (UTF-8 plain text)
        msg.attach(MIMEText(body, "plain", "utf-8"))

        # PDF CV eki
        try:
            with open(target_cv, "rb") as f:
                attach = MIMEApplication(f.read(), _subtype="pdf")
                attach.add_header(
                    "Content-Disposition",
                    "attachment",
                    filename=attach_filename
                )
                msg.attach(attach)
        except Exception as e:
            return {"success": False, "reason": f"CV eki eklenirken hata: {e}"}

        # SMTP Gönderimi
        try:
            context = ssl.create_default_context()
            # Şifredeki boşlukları temizle (Google 16 haneli şifreyi 4x4 blok verir)
            clean_pwd = self.app_password.replace(" ", "")

            with smtplib.SMTP_SSL(self.smtp_host, self.smtp_port, context=context, timeout=30) as server:
                server.login(self.user, clean_pwd)
                server.send_message(msg)

            logger.info(f"[OK] Başvuru e-postası başarıyla gönderildi: {to_email}")
            return {"success": True, "dry_run": False, "message": f"{to_email} adresine başvuru e-postası gönderildi."}

        except smtplib.SMTPAuthenticationError:
            return {
                "success": False,
                "reason": "Gmail SMTP kimlik doğrulama hatası! Lütfen App Password (Uygulama Şifresi) doğruluğunu kontrol edin."
            }
        except Exception as e:
            logger.error(f"E-posta gönderim hatası: {e}")
            return {"success": False, "reason": f"SMTP Hatası: {e}"}
