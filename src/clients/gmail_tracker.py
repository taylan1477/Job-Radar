import os
import re
import ssl
import imaplib
import email
import email.message
from email.header import decode_header
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta
import logging
from typing import List, Dict, Any, Optional

from src.utils.config import GMAIL_USER, GMAIL_APP_PASSWORD

logger = logging.getLogger(__name__)

MAX_EMAIL_BYTES = 5 * 1024 * 1024  # 5 MB
_SIZE_RE = re.compile(rb"RFC822\.SIZE\s+(\d+)")


def _decode_mime_words(raw_header: Optional[str]) -> str:
    """MIME ile kodlanmış başlıkları (örn: UTF-8 / Base64) okunabilir metne dönüştürür."""
    if not raw_header:
        return ""
    try:
        decoded_fragments = decode_header(raw_header)
        header_text = []
        for fragment, encoding in decoded_fragments:
            if isinstance(fragment, bytes):
                header_text.append(fragment.decode(encoding or "utf-8", errors="replace"))
            else:
                header_text.append(str(fragment))
        return "".join(header_text).strip()
    except Exception:
        return str(raw_header)


def _extract_body_text(msg: email.message.Message) -> str:
    """E-posta mesajının gövdesinden salt metin (plain text) içeriği ayıklar."""
    body_parts = []
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            content_disp = str(part.get("Content-Disposition", ""))

            # Ek dosyaları atla
            if "attachment" in content_disp:
                continue

            if content_type == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    body_parts.append(payload.decode(charset, errors="replace"))
            elif content_type == "text/html" and not body_parts:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    # HTML etiketlerini kaba bir şekilde temizle
                    import re
                    clean_text = re.sub(r'<[^>]+>', ' ', payload.decode(charset, errors="replace"))
                    body_parts.append(clean_text)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            body_parts.append(payload.decode(charset, errors="replace"))

    full_body = "\n".join(body_parts)
    # Birden çok boşluğu ve satır sonunu normalize et
    return " ".join(full_body.split())


def _is_linkedin_application_confirmation(subject: str) -> bool:
    """LinkedIn başvuru gönderildi onay e-postası olup olmadığını kontrol eder."""
    s = (subject or "").strip().lower()
    if not s:
        return False
    return (
        ("başvurunuz" in s and "gönderildi" in s)
        or "application was sent" in s
        or "you applied" in s
    )


class GmailTracker:
    """
    Gmail IMAP (SSL) üzerinden başvuru e-posta yanıtlarını tarayan istemci.
    """

    def __init__(
        self,
        user: Optional[str] = None,
        app_password: Optional[str] = None,
        imap_host: str = "imap.gmail.com",
        imap_port: int = 993
    ):
        self.user = user or GMAIL_USER
        self.app_password = app_password or GMAIL_APP_PASSWORD
        self.imap_host = imap_host
        self.imap_port = imap_port

    def is_configured(self) -> bool:
        """Kullanıcı adı ve şifrenin tanımlı olup olmadığını kontrol eder."""
        return bool(self.user and self.app_password and len(self.app_password.replace(" ", "")) >= 16)

    def fetch_recent_emails(self, days: int = 30, limit: int = 500) -> List[Dict[str, Any]]:
        """
        Son N güne ait gelen kutusu (INBOX) e-postalarını çeker.
        Başlık ön filtresiyle LinkedIn makbuz/bülten gürültüsünü atlar ve BODY.PEEK kullanır.
        """
        if not self.is_configured():
            logger.warning("Gmail App Password yapılandırılmamış. E-posta takibi atlanıyor.")
            return []

        days = max(1, min(int(days), 365))
        limit = max(1, min(int(limit), 500))
        clean_pwd = self.app_password.replace(" ", "")
        emails_list = []
        mail = None

        try:
            context = ssl.create_default_context()
            mail = imaplib.IMAP4_SSL(self.imap_host, self.imap_port, ssl_context=context, timeout=30)
            mail.login(self.user, clean_pwd)
            mail.select("INBOX", readonly=True)

            # Tarih arama filtresi (IMAP SINCE formatı: 01-Jan-2024)
            since_date = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
            search_criterion = f'(SINCE "{since_date}")'

            status, msg_ids = mail.search(None, search_criterion)
            if status != "OK" or not msg_ids or not msg_ids[0]:
                return []

            raw_ids = msg_ids[0].split()[::-1][:limit]
            candidate_ids = []

            # Hızlı başlık ön filtresi: LinkedIn makbuz/uyarı maillerini gövde indirmeden atla
            for i in range(0, len(raw_ids), 50):
                chunk = raw_ids[i:i + 50]
                st_hdr, hdr_data = mail.fetch(
                    b",".join(chunk),
                    "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])",
                )
                if st_hdr != "OK" or not hdr_data:
                    candidate_ids.extend(chunk)
                    continue
                for item in hdr_data:
                    if not isinstance(item, tuple) or not isinstance(item[1], bytes):
                        continue
                    meta = item[0].decode("utf-8", errors="ignore")
                    id_match = re.search(r"(\d+)\s+\(", meta)
                    msg_id = id_match.group(1).encode("ascii") if id_match else None
                    if not msg_id:
                        continue
                    parsed_hdr = email.message_from_bytes(item[1])
                    frm_l = _decode_mime_words(parsed_hdr.get("From")).lower()
                    subj_l = _decode_mime_words(parsed_hdr.get("Subject")).lower()

                    if any(s in frm_l for s in (
                        "jobalerts-noreply@linkedin.com",
                        "messages-noreply@linkedin.com",
                        "updates-noreply@linkedin.com",
                    )):
                        continue
                    if "jobs-noreply@linkedin.com" in frm_l and (
                        ("başvurunuz" in subj_l and ("gönderildi" in subj_l or "görüntülendi" in subj_l))
                        or "application was sent" in subj_l
                    ):
                        continue
                    candidate_ids.append(msg_id)

            for msg_id in candidate_ids:
                try:
                    # Büyük ekli e-postaların belleği tüketmesini önle
                    oversized = False
                    size_res, size_data = mail.fetch(msg_id, "(RFC822.SIZE)")
                    if size_res == "OK" and size_data and size_data[0]:
                        raw_meta = size_data[0] if isinstance(size_data[0], bytes) else size_data[0][0]
                        size_match = _SIZE_RE.search(raw_meta or b"")
                        if size_match and int(size_match.group(1)) > MAX_EMAIL_BYTES:
                            oversized = True

                    if oversized:
                        res, data = mail.fetch(msg_id, "(BODY.PEEK[HEADER] BODY.PEEK[1]<0.4096>)")
                        if res != "OK" or not data:
                            continue
                        raw_parts = b"\r\n".join(
                            part[1] for part in data if isinstance(part, tuple) and isinstance(part[1], bytes)
                        )
                        parsed_msg = email.message_from_bytes(raw_parts)
                    else:
                        res, data = mail.fetch(msg_id, "(BODY.PEEK[])")
                        if res != "OK" or not data or not isinstance(data[0], tuple):
                            continue
                        raw_email = data[0][1]
                        parsed_msg = email.message_from_bytes(raw_email)

                    from_hdr = _decode_mime_words(parsed_msg.get("From"))
                    subject_hdr = _decode_mime_words(parsed_msg.get("Subject"))
                    date_hdr = _decode_mime_words(parsed_msg.get("Date"))
                    body_text = _extract_body_text(parsed_msg)

                    emails_list.append({
                        "id": msg_id.decode("utf-8", errors="ignore"),
                        "from": from_hdr,
                        "subject": subject_hdr,
                        "date": date_hdr,
                        "body": body_text[:2000]  # İlk 2000 karakter analiz için yeterlidir
                    })

                except Exception as item_err:
                    logger.debug(f"E-posta ayrıştırma hatası (ID {msg_id}): {item_err}")
                    continue

            return emails_list

        except imaplib.IMAP4.error as auth_err:
            logger.error(f"IMAP Giriş Hatası: {auth_err}")
            return []
        except Exception as e:
            logger.error(f"Gmail IMAP bağlantı hatası: {e}")
            return []
        finally:
            if mail:
                try:
                    mail.close()
                except Exception:
                    pass
                try:
                    mail.logout()
                except Exception:
                    pass

    def count_linkedin_easy_applies_since(self, since_dt: datetime) -> Optional[int]:
        """
        Belirtilen zaman damgasından itibaren LinkedIn başvuru onay e-postalarını sayar.
        Gmail yapılandırılmamışsa veya bağlantı hatası olursa None döndürür.
        """
        if not self.is_configured():
            return None

        if since_dt.tzinfo is None:
            since_dt = since_dt.replace(tzinfo=datetime.now().astimezone().tzinfo)

        clean_pwd = self.app_password.replace(" ", "")
        mail = None
        try:
            context = ssl.create_default_context()
            mail = imaplib.IMAP4_SSL(self.imap_host, self.imap_port, ssl_context=context, timeout=20)
            mail.login(self.user, clean_pwd)

            selected = False
            try:
                st_list, boxes = mail.list()
                if st_list == "OK" and boxes:
                    for box in boxes:
                        line = box.decode("utf-8", errors="replace")
                        if "\\All" in line:
                            all_mail_box = line.split(' "/" ')[-1].strip()
                            st_sel, _ = mail.select(all_mail_box, readonly=True)
                            if st_sel == "OK":
                                selected = True
                                break
            except Exception as list_err:
                logger.debug(f"Gmail klasör listesi alınamadı, INBOX kullanılacak: {list_err}")

            if not selected:
                mail.select("INBOX", readonly=True)

            since_date = (since_dt - timedelta(days=1)).strftime("%d-%b-%Y")
            search_criterion = f'(FROM "jobs-noreply@linkedin.com" SINCE "{since_date}")'
            status, msg_ids = mail.search(None, search_criterion)
            if status != "OK" or not msg_ids or not msg_ids[0]:
                return 0

            ids = msg_ids[0].split()
            count = 0
            for i in range(0, len(ids), 50):
                chunk = b",".join(ids[i:i + 50])
                st_fetch, msg_data = mail.fetch(chunk, "(BODY.PEEK[HEADER.FIELDS (DATE SUBJECT)])")
                if st_fetch != "OK" or not msg_data:
                    continue
                for item in msg_data:
                    if not isinstance(item, tuple) or not isinstance(item[1], bytes):
                        continue
                    parsed_msg = email.message_from_bytes(item[1])
                    subj = _decode_mime_words(parsed_msg.get("Subject", ""))
                    if not _is_linkedin_application_confirmation(subj):
                        continue
                    date_hdr = parsed_msg.get("Date", "")
                    if not date_hdr:
                        continue
                    try:
                        dt = parsedate_to_datetime(date_hdr)
                    except Exception:
                        continue
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=since_dt.tzinfo)
                    if dt >= since_dt:
                        count += 1

            return count
        except Exception as e:
            logger.warning(f"Günlük LinkedIn başvuru sayısı Gmail'den okunamadı: {e}")
            return None
        finally:
            if mail:
                try:
                    mail.close()
                except Exception:
                    pass
                try:
                    mail.logout()
                except Exception:
                    pass
