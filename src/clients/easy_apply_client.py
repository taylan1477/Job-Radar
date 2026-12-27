import time
import os
import re
import sys
import json
import queue
import random
import logging
import threading
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple, Callable
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, BrowserContext, Page, Locator

from src.core.application_generator import ApplicationGenerator
from src.utils.config import CV_PATH, CONFIRM_TIMEOUT_SECONDS
from src.utils.text_norm import normalize_tr

logger = logging.getLogger(__name__)

SESSION_STATE_FILE = Path("linkedin_state.json")
DEFAULT_CV_PATH = CV_PATH
_STDIN_QUEUE: Optional["queue.Queue[str]"] = None
_STDIN_THREAD: Optional[threading.Thread] = None
_STDIN_LOCK = threading.Lock()


def _ensure_stdin_reader() -> "queue.Queue[str]":
    """Non-TTY Windows ortamları için tek seferlik daemon stdin okuyucu başlatır."""
    global _STDIN_QUEUE, _STDIN_THREAD
    with _STDIN_LOCK:
        if _STDIN_QUEUE is None:
            _STDIN_QUEUE = queue.Queue()
        if _STDIN_THREAD is None or not _STDIN_THREAD.is_alive():
            def _reader(q: "queue.Queue[str]") -> None:
                while True:
                    try:
                        line = sys.stdin.readline()
                        if not line:
                            break
                        q.put(line)
                    except Exception:
                        break

            _STDIN_THREAD = threading.Thread(target=_reader, args=(_STDIN_QUEUE,), daemon=True)
            _STDIN_THREAD.start()
        return _STDIN_QUEUE


def prompt_with_timeout(
    prompt: str,
    timeout: float = CONFIRM_TIMEOUT_SECONDS,
    default: str = "e",
    _input_queue: Optional["queue.Queue[str]"] = None,
    pause_keys: Tuple[str, ...] = ("b", "bekle"),
) -> str:
    """
    Kullanıcıdan zaman aşımı destekli girdi alır.
    Süre dolduğunda yanıt gelmemişse varsayılan değeri (örn. 'e') döndürür.
    'B' veya 'bekle' girilirse geri sayım süresiz durur; kullanıcı açıkça 'E' veya 'H'
    seçene kadar bekler (boş ENTER yanlışlıkla onaylamaz).
    """
    def _wait_indefinitely_after_pause(reader_queue: Optional["queue.Queue[str]"] = None) -> str:
        print("\n  [BEKLEME MODU] Geri sayım durduruldu.")
        print("  Karar verdiğinizde 'E' (Gönder) veya 'H' (İptal) yazıp ENTER'a basın:")
        prompt_text = "  Kararınız (E/H): "
        while True:
            if reader_queue is not None:
                ans = reader_queue.get().strip().lower()
            else:
                ans = input(prompt_text).strip().lower()

            if ans in ("e", "evet", "y", "yes"):
                return "e"
            if ans in ("h", "hayır", "hayir", "n", "no"):
                return "h"
            if not ans:
                continue
            prompt_text = "  Lütfen 'E' (Gönder) veya 'H' (İptal) yazın: "

    if timeout <= 0:
        return input(prompt).strip().lower()

    # Test enjeksiyonu: izole queue üzerinden deterministik bekleme
    if _input_queue is not None:
        try:
            ans = _input_queue.get(timeout=timeout).strip().lower()
            if ans in pause_keys:
                return _wait_indefinitely_after_pause(_input_queue)
            return ans
        except queue.Empty:
            print(f"\n  [OTO-ONAY] {timeout:g} saniye içinde tepki gelmedi; başvuru otomatik onaylandı.")
            return default.lower()

    # Windows TTY: msvcrt ile thread oluşturmadan anlık geri sayım
    # (Uzun prompt tek sefer yazılır; kısa '\r  Oto onay: XXs > ' satırı asla sarılmaz/spamlamaz)
    if sys.platform == "win32" and sys.stdin and sys.stdin.isatty():
        import msvcrt

        chars: List[str] = []
        deadline = time.monotonic() + timeout
        last_shown = -1
        started_typing = False

        print(prompt.rstrip())
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                if started_typing:
                    print()
                    ans = "".join(chars).strip().lower()
                    if ans in pause_keys:
                        return _wait_indefinitely_after_pause()
                    return ans
                print(f"\r  Oto onay: {int(timeout)}s doldu -> gönderiliyor.   ")
                return default.lower()

            if not started_typing:
                sec = int(remaining) + (1 if remaining % 1 > 0 else 0)
                if sec != last_shown:
                    last_shown = sec
                    sys.stdout.write(f"\r  Oto onay: {sec:2d}s > ")
                    sys.stdout.flush()

            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):
                    # Ok/fonksiyon tuşunun ikinci kodunu tüket
                    msvcrt.getwch()
                    continue
                if ch == "\x03":
                    raise KeyboardInterrupt
                if ch in ("\r", "\n"):
                    print()
                    ans = "".join(chars).strip().lower()
                    if ans in pause_keys:
                        return _wait_indefinitely_after_pause()
                    return ans
                if ch == "\x08":
                    if chars:
                        chars.pop()
                        sys.stdout.write("\b \b")
                        sys.stdout.flush()
                    continue
                if not started_typing:
                    started_typing = True
                    sys.stdout.write("\r                     \r  > ")
                    sys.stdout.flush()
                    if ch.lower() in pause_keys:
                        sys.stdout.write(ch)
                        sys.stdout.flush()
                        return _wait_indefinitely_after_pause()
                chars.append(ch)
                sys.stdout.write(ch)
                sys.stdout.flush()
            else:
                time.sleep(0.05)

    # POSIX: select.select ile non-blocking bekleme
    if sys.platform != "win32":
        import select

        print(prompt.rstrip())
        sys.stdout.write(f"  Oto onay: {int(timeout)}s > ")
        sys.stdout.flush()
        ready, _, _ = select.select([sys.stdin], [], [], timeout)
        if ready:
            ans = sys.stdin.readline().strip().lower()
            if ans in pause_keys:
                return _wait_indefinitely_after_pause()
            return ans
        print(f"\n  Oto onay: {int(timeout)}s doldu -> gönderiliyor.")
        return default.lower()

    # Windows non-TTY fallback (PyCharm / piped stdin): tek paylaşımlı daemon thread
    q = _ensure_stdin_reader()
    while True:
        try:
            q.get_nowait()
        except queue.Empty:
            break

    print(prompt.rstrip())
    sys.stdout.write(f"  Oto onay: {int(timeout)}s > ")
    sys.stdout.flush()
    try:
        ans = q.get(timeout=timeout).strip().lower()
        if ans in pause_keys:
            return _wait_indefinitely_after_pause(q)
        return ans
    except queue.Empty:
        print(f"\n  Oto onay: {int(timeout)}s doldu -> gönderiliyor.")
        return default.lower()
_TR_ASCII_TABLE = str.maketrans("çğıİöşüÇĞÖŞÜ", "cgiIosuCGOSU")
_EXCLUDED_CARD_ACTION_WORDS = ("indir", "download", "sil", "delete", "kaldir", "remove", "goruntule", "preview")
_RESUME_CARD_SELECTORS = (
    ".jobs-document-upload-redesign-card__container",
    "[class*='document-upload-redesign-card__container']",
    "[data-test-resume-card]",
    "[class*='resume-card']",
)


def _normalize_ascii_lower(text: str) -> str:
    """Türkçe karakterleri ASCII'ye çevirip küçük harfe normalize eder."""
    return normalize_tr(str(text or "")).translate(_TR_ASCII_TABLE)


def _resume_name_matches(card_text: str, target_cv: Path) -> bool:
    """
    LinkedIn CV kartındaki metnin (tam veya '...' ile kısaltılmış) hedef PDF
    dosyasıyla eşleşip eşleşmediğini doğrular.
    """
    if not card_text or not target_cv:
        return False

    norm_card = _normalize_ascii_lower(card_text)
    target_name = _normalize_ascii_lower(target_cv.name)
    target_stem = _normalize_ascii_lower(target_cv.stem)

    if not target_stem:
        return False

    card_unified = re.sub(r"[\s_]+", "_", norm_card)
    name_unified = re.sub(r"[\s_]+", "_", target_name)
    stem_unified = re.sub(r"[\s_]+", "_", target_stem)

    if target_name in norm_card or target_stem in norm_card:
        return True
    if name_unified in card_unified or stem_unified in card_unified:
        return True

    # LinkedIn'in '...' veya '…' ile kısaltılmış kart adlarını eşleştir
    segments = re.split(r"[\r\n\t ]+", norm_card)
    for line in re.split(r"[\r\n]+", norm_card):
        line_stripped = line.strip()
        if line_stripped:
            segments.append(line_stripped)

    for seg in segments:
        seg_clean = seg.strip()
        if seg_clean.endswith("...") or seg_clean.endswith("…"):
            prefix = seg_clean.rstrip(".… ").strip()
            prefix_unified = re.sub(r"[\s_]+", "_", prefix).strip("_")
            if len(prefix_unified) >= 12 and stem_unified.startswith(prefix_unified):
                return True

    return False


def is_valid_linkedin_url(url: str) -> bool:
    """URL'nin gerçekten HTTPS LinkedIn alan adına ait olduğunu doğrular."""
    if not url or not isinstance(url, str):
        return False
    raw = url.strip()
    if any(c in raw for c in ("\r", "\n", "\x00")):
        return False
    try:
        parsed = urlparse(raw)
    except Exception:
        return False
    if parsed.scheme != "https" or not parsed.hostname or "@" in parsed.netloc:
        return False
    host = parsed.hostname.lower()
    return host == "linkedin.com" or host.endswith(".linkedin.com")


def is_linkedin_job_url(url: str) -> bool:
    """URL'nin yalnızca LinkedIn iş ilanı (/jobs/view/) sayfası olduğunu doğrular (/in/ profillerini eler)."""
    if not is_valid_linkedin_url(url):
        return False
    return "/jobs/view/" in urlparse(url.strip()).path.lower()


def _canonical_linkedin_url(url: str) -> str:
    """Ülke alt alan adlarını (örn. tr.linkedin.com) doğrudan www.linkedin.com adresine çevirir."""
    raw = (url or "").strip()
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower()
        if parsed.scheme == "https" and host.endswith(".linkedin.com") and host != "www.linkedin.com":
            return parsed._replace(netloc="www.linkedin.com").geturl()
    except Exception:
        pass
    return raw


def _extract_linkedin_job_id(url: str) -> str:
    """LinkedIn /jobs/view/... URL'sinden sayısal ilan ID'sini ayıklar."""
    m = re.search(r"/jobs/view/(?:[^/?#]*-)?(\d+)", (url or "").lower())
    return m.group(1) if m else ""


def _find_label_for(dialog: Locator, el_id: str) -> Locator:
    """DOM ID değerini CSS seçici enjeksiyonuna karşı güvenle kaçışlayarak label bulur."""
    return dialog.locator(f"label[for={json.dumps(el_id)}]").first


class LinkedInEasyApplyClient:
    """
    LinkedIn Easy Apply (Kolay Başvuru) Form Otomasyon İstemcisi.
    Playwright ve AI destekli form yanıtlayıcı kullanarak başvuruları tamamlar.
    """

    def __init__(
        self,
        session_file: Path = SESSION_STATE_FILE,
        cv_path: Path = DEFAULT_CV_PATH,
        app_generator: Optional[ApplicationGenerator] = None,
        allow_cv_upload: bool = False,
        confirm_timeout: float = CONFIRM_TIMEOUT_SECONDS,
    ):
        self.session_file = session_file
        self.cv_path = cv_path
        self.generator = app_generator or ApplicationGenerator()
        self.allow_cv_upload = allow_cv_upload
        self.confirm_timeout = confirm_timeout

    def save_session_interactively(self):
        """
        Kullanıcının tarayıcı üzerinden LinkedIn'e tek seferlik manuel giriş
        yapmasını sağlar ve session cookies/state'i kaydeder.
        """
        print("\n" + "=" * 60)
        print("  LinkedIn Manuel Oturum Açma (Tek Seferlik)")
        print("=" * 60)
        print("  Açılan tarayıcıda kullanıcı adı, şifre ve varsa 2FA ile giriş yapın.")
        print("  Giriş tamamlanıp ana akış (feed) yüklendiğinde oturum otomatik kaydedilecektir.")
        print("=" * 60 + "\n")

        with sync_playwright() as p:
            launch_args = [
                "--disable-blink-features=AutomationControlled",
                "--disable-infobars"
            ]
            if os.getenv("PLAYWRIGHT_NO_SANDBOX") == "1":
                launch_args.append("--no-sandbox")
            browser = p.chromium.launch(headless=False, args=launch_args)
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
            context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
            page = context.new_page()
            page.goto("https://www.linkedin.com/login", timeout=60000)

            print("  [BEKLENİYOR] Lütfen tarayıcıda giriş yapın (Maksimum 3 dakika bekleniyor)...")
            try:
                page.wait_for_url(lambda u: "feed" in u or "mynetwork" in u or "jobs" in u, timeout=180000)
                time.sleep(3)
                context.storage_state(path=str(self.session_file))
                print(f"\n  [BAŞARILI] Oturum kaydedildi: {self.session_file}")
            except Exception as e:
                print(f"\n  [HATA] Oturum kaydedilemedi: {e}")
            finally:
                browser.close()

    def has_valid_session(self) -> bool:
        """Kayıtlı oturum dosyasının varlığını kontrol eder."""
        return self.session_file.exists() and self.session_file.stat().st_size > 50

    def _is_primary_action_element(self, el: Locator, current_url: str = "") -> bool:
        """Benzer iş ilanları kartlarını eleyip yalnızca üst karttaki birincil aksiyon butonlarını doğrular."""
        try:
            if not el.is_visible():
                return False
            box = el.bounding_box()
            if not box or box["y"] >= 750 or box["width"] <= 0 or box["height"] <= 0:
                return False
            href = (el.get_attribute("href") or "").lower()
            if "/jobs/view/" in href:
                page_url = current_url or (el.page.url if getattr(el, "page", None) else "")
                href_id = _extract_linkedin_job_id(href)
                cur_id = _extract_linkedin_job_id(page_url)
                if not (href_id and cur_id and href_id == cur_id):
                    return False
            txt = normalize_tr(el.inner_text() or "").strip()
            if len(txt) > 45:
                return False
            return True
        except Exception:
            return False

    def _has_top_card_applied_badge(self, page: Page) -> bool:
        """Üst ilan kartında (y < 750) 'Başvuru gönderildi' / 'Application sent' rozetini tespit eder."""
        try:
            return bool(page.evaluate("""
                () => {
                    const exactRe = /^(başvuru gönderildi|başvurunuz gönderildi|başvuruldu|application sent|application submitted|your application was sent|applied(\\s+\\d+.*)?)$/i;
                    const phraseRe = /başvuru gönderildi|başvurunuz gönderildi|application sent|application submitted|your application was sent/i;
                    const nodes = document.querySelectorAll('span, div, p, h2, h3, strong');
                    for (const el of nodes) {
                        if (el.children.length > 0) continue;
                        const r = el.getBoundingClientRect();
                        if (r.width === 0 || r.height === 0 || r.top < 0 || r.top >= 750) continue;
                        const t = (el.innerText || '').trim().replace(/\\s+/g, ' ');
                        if (!t || t.length > 60) continue;
                        if (exactRe.test(t) || phraseRe.test(t)) return true;
                    }
                    return false;
                }
            """))
        except Exception:
            return False

    def _inspect_job_page(self, page: Page, response=None) -> Dict[str, Any]:
        """Açık LinkedIn ilan sayfasını tıklama/başvuru yapmadan sınıflandırır."""
        cur_url = (page.url or "").lower()
        if any(p in cur_url for p in ("linkedin.com/login", "/authwall", "/checkpoint/")):
            return {
                "status": "session_expired",
                "reason": "LinkedIn oturumu sona ermiş görünüyor. Lütfen Menü 7'den tekrar giriş yapın.",
            }

        try:
            action_loc = page.locator(
                "button:has-text('Kolay'), button:has-text('Easy'), "
                "a:has-text('Kolay'), a:has-text('Easy'), "
                "button:has-text('Başvur'), a:has-text('Başvur'), "
                "button:has-text('Apply'), a:has-text('Apply'), "
                ".jobs-apply-button, #jobs-apply-button-id, .artdeco-inline-feedback"
            )
            status_loc = page.locator(
                "text=/Başvuru gönderildi|Başvurunuz gönderildi|Application sent|Application submitted|"
                "Artık başvuru kabul etmiyor|Şu an başvuru kabul etmiyor|Başvuru kabul etmiyor|"
                "No longer accepting applications|Not accepting applications/i"
            )
            action_loc.or_(status_loc).first.wait_for(state="visible", timeout=8000)
        except Exception:
            pass
        time.sleep(0.4)

        try:
            body_text = page.locator("body").inner_text().lower()
        except Exception:
            body_text = ""

        # ÖNCE 'Zaten Başvurulmuş' kontrolü (kapanmış ilanlarda ve benzer ilan kartlarında yanıltmasın!)
        if self._has_top_card_applied_badge(page) or self._is_application_submitted(
            page, page.locator("dialog:visible, [role='dialog']:visible").first
        ):
            return {
                "status": "already_applied",
                "reason": "Bu ilana LinkedIn üzerinden daha önce başvurulmuş.",
            }

        if any(phrase in body_text for phrase in [
            "artık başvuru kabul etmiyor",
            "artık başvuru kabul edilmiyor",
            "şu an başvuru kabul etmiyor",
            "başvuru kabul etmiyor",
            "başvuru kabul edilmiyor",
            "no longer accepting applications",
            "not accepting applications",
            "bu iş ilanı artık yayında değil",
            "bu iş ilanı kapandı",
        ]):
            return {
                "status": "expired",
                "reason": "İlanın süresi dolmuş (LinkedIn: Artık başvuru kabul etmiyor).",
            }

        # Birincil Easy Apply butonu (sadece üst kart, /jobs/view/ kartları hariç)
        easy_apply_selectors = (
            ".jobs-apply-button, #jobs-apply-button-id, [data-live-test-job-apply-button]",
            "button, a",
        )
        for sel in easy_apply_selectors:
            for el in page.locator(sel).all():
                if not self._is_primary_action_element(el, current_url=page.url):
                    continue
                try:
                    txt = normalize_tr(el.inner_text() or "")
                    aria = normalize_tr(el.get_attribute("aria-label") or "")
                    if "kolay" in txt or "easy" in txt or "kolay" in aria or "easy" in aria:
                        return {"status": "easy_apply", "button": el}
                except Exception:
                    continue

        # Günlük Easy Apply limiti / yumuşak hız sınırı / güvenlik doğrulaması kontrolü
        if any(p in body_text for p in (
            "reached today's easy apply limit",
            "daily easy apply limit",
            "günlük kolay başvuru limit",
        )):
            return {
                "status": "rate_limited",
                "reason": "LinkedIn günlük Easy Apply limitine ulaşıldı.",
            }

        if (
            any(p in body_text for p in (
                "security verification", "güvenlik doğrulaması", "quick security check",
                "too many requests", "bir sorun oluştu", "something went wrong",
            ))
            or ("oturum açın" in body_text and "şifre" in body_text)
            or ("sign in" in body_text and "password" in body_text)
        ):
            return {
                "status": "rate_limited",
                "reason": "LinkedIn güvenlik/hız sınırı veya oturum doğrulaması tespit edildi.",
            }

        # Birincil harici başvuru kontrolü (aynı üst kart ve /jobs/view/ filtresiyle)
        for el in page.locator("a, button").all():
            if not self._is_primary_action_element(el, current_url=page.url):
                continue
            try:
                txt = normalize_tr(el.inner_text() or "").strip()
                aria = normalize_tr(el.get_attribute("aria-label") or "")
                combined = f"{txt} {aria}"
                if txt in ("başvuruldu", "applied"):
                    continue
                if ("başvur" in combined or "apply" in combined) and not ("kolay" in combined or "easy" in combined):
                    return {
                        "status": "no_easy_apply",
                        "is_external": True,
                        "button": el,
                        "reason": "İlan Easy Apply değil (Şirketin harici kariyer sitesine yönlendiriyor).",
                    }
            except Exception:
                continue

        # HTTP 429/999/403/5xx ancak sayfada geçerli ilan aksiyonu da yüklenmediyse rate_limited sayılır
        # (tr.linkedin.com ilk yanıtta 429 verip www.linkedin.com'a 200 ile yönlendirebiliyor)
        if response is not None:
            http_status = getattr(response, "status", 200)
            if http_status in (429, 999, 403, 500, 502, 503):
                return {
                    "status": "rate_limited",
                    "reason": f"LinkedIn HTTP {http_status} döndürdü ve ilan içeriği yüklenemedi.",
                }

        return {
            "status": "unknown",
            "reason": "Sayfada başvuru butonu yüklenmedi (hız sınırı veya geçici yükleme hatası) — tablo değiştirilmedi.",
        }

    def classify_jobs(
        self,
        jobs: List[Dict[str, Any]],
        on_result: Optional[Callable[[Dict[str, Any], Dict[str, Any]], None]] = None,
        headless: bool = True,
        delay_range: Tuple[float, float] = (2.0, 4.0),
    ) -> Dict[str, Any]:
        """
        Tek bir tarayıcı oturumu kullanarak verilen LinkedIn ilanlarını başvuru yapmadan sınıflandırır.
        """
        if not self.has_valid_session():
            return {
                "success": False,
                "reason": "LinkedIn oturumu (linkedin_state.json) bulunamadı. Lütfen önce giriş yapın.",
            }

        counts: Dict[str, Any] = {
            "success": True,
            "checked": 0,
            "easy_apply": 0,
            "no_easy_apply": 0,
            "expired": 0,
            "already_applied": 0,
            "unknown": 0,
            "errors": 0,
            "session_expired": False,
            "rate_limited": False,
            "interrupted": False,
        }

        with sync_playwright() as p:
            launch_args = [
                "--disable-blink-features=AutomationControlled",
                "--disable-infobars",
            ]
            if os.getenv("PLAYWRIGHT_NO_SANDBOX") == "1":
                launch_args.append("--no-sandbox")
            browser = p.chromium.launch(headless=headless, args=launch_args)
            context = browser.new_context(
                storage_state=str(self.session_file),
                viewport={"width": 1280, "height": 800},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            )
            context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
            page = context.new_page()
            page.set_default_timeout(10000)

            consecutive_unknown = 0
            try:
                total = len(jobs)
                for idx, job in enumerate(jobs, 1):
                    link = str(job.get("link") or "").strip()
                    if not is_linkedin_job_url(link):
                        counts["errors"] += 1
                        if on_result:
                            on_result(job, {"status": "error", "reason": f"Geçerli bir LinkedIn iş ilanı bağlantısı (/jobs/view/) değil: {link}"})
                        continue

                    try:
                        response = page.goto(_canonical_linkedin_url(link), timeout=30000)
                        page.wait_for_load_state("domcontentloaded")
                        info = self._inspect_job_page(page, response=response)
                    except Exception as e:
                        counts["errors"] += 1
                        counts["checked"] += 1
                        consecutive_unknown += 1
                        if on_result:
                            on_result(job, {"status": "error", "reason": str(e)})
                        if consecutive_unknown >= 3:
                            counts["rate_limited"] = True
                            if on_result:
                                on_result(job, {"status": "rate_limited", "reason": "Üst üste 3 hata/yükleme sorunu nedeniyle hız sınırı koruması devreye girdi."})
                            break
                        continue

                    result_info = {k: v for k, v in info.items() if k != "button"}
                    status = result_info.get("status", "error")
                    counts["checked"] += 1

                    if status == "session_expired":
                        counts["session_expired"] = True
                        if on_result:
                            on_result(job, result_info)
                        break

                    if status == "rate_limited":
                        counts["rate_limited"] = True
                        if on_result:
                            on_result(job, result_info)
                        break

                    if status in ("unknown", "error"):
                        consecutive_unknown += 1
                    else:
                        consecutive_unknown = 0

                    if status in counts and isinstance(counts[status], int):
                        counts[status] += 1
                    else:
                        counts["errors"] += 1

                    if on_result:
                        on_result(job, result_info)

                    if consecutive_unknown >= 3:
                        counts["rate_limited"] = True
                        if on_result:
                            on_result(job, {"status": "rate_limited", "reason": "Üst üste 3 belirsiz sayfa nedeniyle yanlış işaretlemeyi önlemek için tarama durduruldu."})
                        break

                    if idx < total:
                        time.sleep(random.uniform(delay_range[0], delay_range[1]))

            except KeyboardInterrupt:
                counts["interrupted"] = True
            finally:
                browser.close()

        return counts

    def apply_to_job(
        self,
        job_url: str,
        dry_run: bool = False,
        human_in_the_loop: bool = True,
        cv_path: Optional[Path] = None,
        allow_cv_upload: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """
        Belirtilen LinkedIn ilanına Easy Apply ile başvurur.
        dry_run=True ise son 'Gönder (Submit)' butonuna basmadan önceki aşamada durur.
        human_in_the_loop=True ise son adıma gelindiğinde kullanıcı onayı ister.
        cv_path: Özel/dinamik olarak seçilen CV dosyası yolu (belirtilmezse varsayılan CV kullanılır).
        allow_cv_upload: False ise yalnızca LinkedIn'de kayıtlı CV kartları seçilir, yeni dosya yüklenmez.
        """
        if not is_linkedin_job_url(job_url):
            return {"success": False, "reason": f"Geçerli bir LinkedIn iş ilanı bağlantısı (/jobs/view/) değil: {job_url}"}

        if not self.has_valid_session():
            return {"success": False, "reason": "LinkedIn oturumu (linkedin_state.json) bulunamadı. Lütfen önce giriş yapın."}

        effective_cv = cv_path or self.cv_path
        headless_mode = not human_in_the_loop and not dry_run

        with sync_playwright() as p:
            launch_args = [
                "--disable-blink-features=AutomationControlled",
                "--disable-infobars"
            ]
            if os.getenv("PLAYWRIGHT_NO_SANDBOX") == "1":
                launch_args.append("--no-sandbox")
            browser = p.chromium.launch(headless=headless_mode, args=launch_args)
            context = browser.new_context(
                storage_state=str(self.session_file),
                viewport={"width": 1280, "height": 800},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
            context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
            page = context.new_page()
            page.set_default_timeout(10000)

            try:
                response = page.goto(_canonical_linkedin_url(job_url), timeout=30000)
                page.wait_for_load_state("domcontentloaded")

                info = self._inspect_job_page(page, response=response)
                status = info.get("status")
                if status == "session_expired":
                    return {
                        "success": False,
                        "session_expired": True,
                        "reason": info.get("reason", "LinkedIn oturumu sona ermiş görünüyor."),
                    }
                if status in ("rate_limited", "unknown"):
                    return {
                        "success": False,
                        "rate_limited": True,
                        "reason": info.get("reason", "Sayfada başvuru butonu yüklenemedi (hız sınırı veya geçici hata)."),
                    }
                if status == "expired":
                    return {
                        "success": False,
                        "is_expired": True,
                        "reason": info.get("reason", "İlanın süresi dolmuş."),
                    }
                if status == "already_applied":
                    return {
                        "success": False,
                        "already_applied": True,
                        "reason": info.get("reason", "Bu ilana LinkedIn üzerinden daha önce başvurulmuş."),
                    }
                if status != "easy_apply":
                    res: Dict[str, Any] = {
                        "success": False,
                        "no_easy_apply": True,
                        "reason": info.get("reason", "İlanda Kolay Başvuru (Easy Apply) butonu bulunamadı."),
                    }
                    if info.get("is_external"):
                        res["is_external"] = True
                    return res

                easy_apply_btn = info["button"]
                easy_apply_btn.click(timeout=5000)
                dialog = page.locator("dialog:visible, [role='dialog']:visible").first
                try:
                    dialog.wait_for(state="visible", timeout=5000)
                except Exception:
                    pass
                time.sleep(0.4)
                if not dialog.is_visible():
                    return {"success": False, "reason": "Başvuru penceresi (dialog) açılamadı."}

                # Form adımlarını geçme döngüsü
                max_steps = 10
                current_step = 0
                manual_interventions = 0
                auto_retried_step_sig = ""

                while current_step < max_steps:
                    current_step += 1

                    if self._is_application_submitted(page, dialog):
                        return {"success": True, "dry_run": False, "message": "Başvuru tamamlandı!"}

                    # 1. Mevcut adımdaki alanları doldur (CV, sorular, seçenekler)
                    self._fill_step_inputs(dialog, cv_path=effective_cv, allow_cv_upload=allow_cv_upload)
                    time.sleep(0.3)

                    # 2. Gönder (Submit) butonu kontrolü
                    submit_btn = None
                    for b in dialog.locator("button").all():
                        if not b.is_visible():
                            continue
                        txt = normalize_tr(b.inner_text())
                        aria = normalize_tr(b.get_attribute("aria-label") or "")
                        # Gönder/Submit anahtar kelimelerini ara, iptal/geri/düzenle butonlarını ele
                        if any(k in txt or k in aria for k in ["başvuruyu gönder", "submit application", "gönder", "submit"]) and not any(k in txt or k in aria for k in ["iptal", "cancel", "geri", "back", "düzenle", "edit"]):
                            submit_btn = b
                            break

                    if submit_btn:
                        if dry_run:
                            return {"success": True, "dry_run": True, "message": "Form adımları tamamlandı. Dry-run modunda Gönder butonuna basılmadı."}

                        if human_in_the_loop:
                            confirm = prompt_with_timeout(
                                "  ✓ Form hazır — Gönderilsin mi? (E | H | B)",
                                timeout=self.confirm_timeout,
                                default="e",
                            )
                            if confirm not in ("", "e", "evet", "y", "yes"):
                                return {"success": False, "reason": "Kullanıcı onayı verilmedi (iptal edildi)."}

                        submit_btn.click()
                        time.sleep(1.5)
                        return {"success": True, "dry_run": False, "message": "Başvuru başarıyla gönderildi!"}

                    # 3. İleri / İncele (Next / Review) butonunu bul ve tıkla
                    next_btn = None
                    for b in dialog.locator("button").all():
                        if not b.is_visible():
                            continue
                        txt = normalize_tr(b.inner_text())
                        aria = normalize_tr(b.get_attribute("aria-label") or "")
                        if any(k in txt or k in aria for k in ["ileri", "next", "incele", "review", "sonraki"]):
                            next_btn = b
                            break

                    if next_btn:
                        try:
                            step_before = (dialog.inner_text() or "").strip()[:300]
                        except Exception:
                            step_before = ""

                        next_btn.click()
                        time.sleep(0.8)

                        # Olası form doğrulama uyarılarını ve aynı adımda takılmayı kontrol et
                        errors = self._detect_validation_errors(dialog)
                        try:
                            step_after = (dialog.inner_text() or "").strip()[:300]
                        except Exception:
                            step_after = ""
                        stayed_same = bool(step_before) and step_after == step_before

                        if errors or stayed_same:
                            # İlk takılmada hata veren radio/checkbox alanlarını React-uyumlu yeniden tıkla ve 1 kez otomatik dene
                            if step_before and auto_retried_step_sig != step_before:
                                auto_retried_step_sig = step_before
                                resynced = self._resync_error_radios_and_checkboxes(dialog)
                                if resynced:
                                    time.sleep(0.3)
                                    next_btn.click(timeout=5000)
                                    time.sleep(0.8)
                                    errors = self._detect_validation_errors(dialog)
                                    try:
                                        step_after = (dialog.inner_text() or "").strip()[:300]
                                    except Exception:
                                        step_after = ""
                                    stayed_same = bool(step_before) and step_after == step_before
                                    if not errors and not stayed_same:
                                        continue

                            detail = "; ".join(errors) if errors else "Aynı form adımında takılı kalındı."
                            logger.info(f"  [UYARI] Form adımı doğrulama uyarısı: {detail}")
                            if human_in_the_loop and manual_interventions < 5:
                                manual_interventions += 1
                                print(f"\n  ⚠ Form ilerleyemedi: {detail}")
                                print("    Düzeltip (veya kendiniz gönderip) ENTER basın | H: Atla | B: Başvuruldu")
                                user_act = input("  > ").strip().lower()
                                if user_act in ("h", "hayır", "hayir", "n", "no", "atla", "skip"):
                                    return {"success": False, "reason": "Doğrulama hatası sonrası kullanıcı ilanı atladı."}
                                if user_act in ("b", "başvuruldu", "basvuruldu"):
                                    return {"success": True, "dry_run": False, "message": "Başvuru manuel olarak tamamlandı ('Başvuruldu' olarak kaydediliyor)."}
                                if self._is_application_submitted(page, dialog):
                                    return {"success": True, "dry_run": False, "message": "Başvuru manuel müdahale sonrası tamamlandı!"}
                                if not dialog.is_visible():
                                    closed_confirm = input("  Pencere kapandı — tamamlandı mı? (E/ENTER: Evet | H: Hayır): ").strip().lower()
                                    if closed_confirm in ("", "e", "evet", "y", "yes", "b", "başvuruldu", "basvuruldu"):
                                        return {"success": True, "dry_run": False, "message": "Başvuru manuel olarak tamamlandı ('Başvuruldu' olarak kaydediliyor)."}
                                    return {"success": False, "reason": "Başvuru penceresi kapatıldı (tamamlanmadı)."}
                                current_step = max(0, current_step - 1)
                                continue
                        else:
                            auto_retried_step_sig = ""
                    else:
                        break

                return {"success": False, "reason": "Form adımları tamamlanamadı veya beklenmeyen bir doğrulama hatası oluştu."}

            except Exception as e:
                return {"success": False, "reason": str(e)}
            finally:
                browser.close()

    def _is_application_submitted(self, page: Page, dialog: Locator) -> bool:
        """Başvurunun manuel veya otomatik olarak tamamlandığını güvenli sinyallerle doğrular."""
        confirm_phrases = (
            "başvurunuz gönderildi",
            "başvuru gönderildi",
            "şirketine gönderildi",
            "application sent",
            "application submitted",
            "your application was sent",
        )
        try:
            dlg_visible = dialog.is_visible()
        except Exception:
            dlg_visible = False

        if dlg_visible:
            try:
                dlg_txt = normalize_tr(dialog.inner_text() or "")
                if any(ph in dlg_txt for ph in confirm_phrases):
                    return True

                has_done = False
                has_nav = False
                for b in dialog.locator("button").all():
                    try:
                        if not b.is_visible():
                            continue
                        txt = normalize_tr(b.inner_text() or "").strip()
                        aria = normalize_tr(b.get_attribute("aria-label") or "").strip()
                        combined = f"{txt} {aria}"
                        if txt in ("bitti", "done") or aria in ("bitti", "done"):
                            has_done = True
                        if any(k in combined for k in ("ileri", "next", "incele", "review", "sonraki", "gönder", "submit")):
                            has_nav = True
                    except Exception:
                        continue
                if has_done and not has_nav:
                    return True
            except Exception as e:
                logger.debug(f"Dialog gönderim durumu kontrol edilemedi: {e}")
            return False

        # Dialog kapandıysa yalnızca güçlü onay cümlelerini veya LinkedIn başvuru rozetlerini kontrol et
        try:
            body_txt = normalize_tr(page.locator("body").inner_text() or "")
            if any(ph in body_txt for ph in confirm_phrases):
                return True
        except Exception:
            pass

        try:
            badges = page.locator(
                ".artdeco-inline-feedback--success, "
                ".post-apply-timeline, "
                "[class*='post-apply'], "
                "[class*='jobs-s-apply']"
            ).all()
            for el in badges:
                try:
                    if not el.is_visible():
                        continue
                    b_txt = normalize_tr(el.inner_text() or "")
                    if any(k in b_txt for k in ("başvuruldu", "applied", "gönderildi")):
                        return True
                except Exception:
                    continue
        except Exception:
            pass

        return False

    def _detect_validation_errors(self, dialog: Locator) -> List[str]:
        """Dialog içindeki görünür form doğrulama hatalarını tekilleştirerek döndürür."""
        errors: List[str] = []
        seen = set()
        try:
            err_els = dialog.locator(
                ".artdeco-inline-feedback--error, "
                "[data-test-form-element-error-messages], "
                ".fb-dash-form-element__error-field, "
                "[role='alert']"
            ).all()
            for el in err_els:
                try:
                    if el.is_visible():
                        txt = (el.inner_text() or "").strip()
                        if txt and txt not in seen:
                            seen.add(txt)
                            errors.append(txt)
                except Exception:
                    continue

            if not errors:
                invalids = dialog.locator("[aria-invalid='true']").all()
                if any(el.is_visible() for el in invalids):
                    errors.append("Geçersiz giriş (aria-invalid)")
        except Exception as e:
            logger.debug(f"Doğrulama hatası okunamadı: {e}")
        return errors

    def _find_best_option_index(self, options: List[str], answer: str, skip_zero: bool = False) -> Optional[int]:
        """Seçenek listesinden cevaba en uygun indeksi bulur (tam -> kelime sınırı -> alt metin)."""
        ans_l = (answer or "").strip().lower()
        if not ans_l:
            return None

        def _eligible(opt: str) -> bool:
            return not (skip_zero and ApplicationGenerator._is_zero_value(opt))

        for idx, opt in enumerate(options):
            if _eligible(opt) and opt.strip().lower() == ans_l:
                return idx
        pattern = r"(?<!\w)" + re.escape(ans_l) + r"(?!\w)"
        for idx, opt in enumerate(options):
            if _eligible(opt) and re.search(pattern, opt.lower()):
                return idx
        for idx, opt in enumerate(options):
            opt_l = opt.strip().lower()
            if _eligible(opt) and opt_l and (ans_l in opt_l or opt_l in ans_l):
                return idx
        return None

    def _extract_label(self, dialog: Locator, el: Locator) -> str:
        """Bir form elemanının (input, select, radio) sorusunu/etiketini DOM hiyerarşisinden tespit eder."""
        generic_labels = {
            "single line text", "tek satırlı metin", "tek satirli metin",
            "required", "zorunlu", "text", "input", "answer", "yanıt", "yanit", "cevap",
        }
        try:
            # 1. Anlamlı aria-label
            aria = (el.get_attribute("aria-label") or "").strip()
            if aria and normalize_tr(aria) not in generic_labels:
                return aria

            # 1b. aria-labelledby
            labelled_by = (el.get_attribute("aria-labelledby") or "").strip()
            if labelled_by:
                parts: List[str] = []
                for ref_id in labelled_by.split():
                    ref_el = dialog.locator(f"[id={json.dumps(ref_id)}]").first
                    if ref_el.count() > 0:
                        t = (ref_el.inner_text() or "").strip()
                        if t:
                            parts.append(t)
                joined = " ".join(parts).strip()
                if joined and normalize_tr(joined) not in generic_labels:
                    return joined

            # 2. Associated <label for="id">
            el_id = el.get_attribute("id") or ""
            if el_id:
                lbl = _find_label_for(dialog, el_id)
                if lbl.count() > 0 and lbl.is_visible():
                    txt = lbl.inner_text().strip()
                    if txt and normalize_tr(txt) not in generic_labels:
                        return txt

            # 3. Kapsayıcı (container) içindeki label, legend veya başlık span'ı
            parent_txt = el.evaluate("""
                e => {
                    const wrappingLabel = e.closest('label');
                    if (wrappingLabel && wrappingLabel.innerText.trim()) return wrappingLabel.innerText.trim();
                    const container = e.closest(
                        '.fb-dash-form-element, .jobs-easy-apply-form-section__grouping, ' +
                        '.jobs-easy-apply-form-element, fieldset, div.mb4, ' +
                        '[data-test-form-element], [data-test-single-line-text-form-component], ' +
                        "[class*='form-element'], [class*='form-component']"
                    );
                    if (container) {
                        const lbl = container.querySelector('label, legend, span.fb-form-element-label, span.t-14, span.visually-hidden');
                        if (lbl && lbl.innerText.trim()) return lbl.innerText.trim();
                    }
                    let prev = e.previousElementSibling;
                    if (prev && ['LABEL', 'P', 'SPAN'].includes(prev.tagName) && prev.innerText.trim()) {
                        return prev.innerText.trim();
                    }
                    return '';
                }
            """)
            if parent_txt and parent_txt.strip() and normalize_tr(parent_txt.strip()) not in generic_labels:
                return parent_txt.strip()

            # 4. placeholder
            ph = (el.get_attribute("placeholder") or "").strip()
            if ph and normalize_tr(ph) not in generic_labels:
                return ph
        except Exception:
            pass
        return ""

    def _is_excluded_card_action(self, el: Locator) -> bool:
        """İndir, sil, kaldır veya önizleme butonlarını tıklamaktan kaçınır."""
        try:
            aria = _normalize_ascii_lower(el.get_attribute("aria-label") or "")
            title = _normalize_ascii_lower(el.get_attribute("title") or "")
            txt = _normalize_ascii_lower(el.inner_text() or "")
            combined = f"{aria} {title} {txt}"
            return any(w in combined for w in _EXCLUDED_CARD_ACTION_WORDS)
        except Exception:
            return False

    def _collect_resume_card_text(self, card: Locator) -> str:
        """CV kartının dosya adı bilgisini (indir/sil butonları hariç) toplar."""
        parts: List[str] = []
        try:
            raw_text = card.evaluate("""
                el => {
                    const clone = el.cloneNode(true);
                    clone.querySelectorAll('button, a').forEach(node => {
                        const meta = ((node.getAttribute('aria-label') || '') + ' ' + (node.getAttribute('title') || '') + ' ' + (node.innerText || '')).toLowerCase();
                        if (/indir|download|sil|delete|kaldır|kaldir|remove|görüntüle|goruntule|preview/.test(meta)) {
                            node.remove();
                        }
                    });
                    const chunks = [clone.innerText || ''];
                    if (el.getAttribute('aria-label')) chunks.push(el.getAttribute('aria-label'));
                    if (el.getAttribute('title')) chunks.push(el.getAttribute('title'));
                    el.querySelectorAll('[aria-label], [title], [data-test-file-name]').forEach(n => {
                        const meta = ((n.getAttribute('aria-label') || '') + ' ' + (n.getAttribute('title') || '')).toLowerCase();
                        if (!/indir|download|sil|delete|kaldır|kaldir|remove|görüntüle|goruntule|preview/.test(meta)) {
                            if (n.getAttribute('aria-label')) chunks.push(n.getAttribute('aria-label'));
                            if (n.getAttribute('title')) chunks.push(n.getAttribute('title'));
                            if (n.getAttribute('data-test-file-name')) chunks.push(n.getAttribute('data-test-file-name'));
                        }
                    });
                    return chunks.join('\\n');
                }
            """)
            if raw_text:
                parts.append(str(raw_text))
        except Exception as e:
            logger.debug(f"CV kart metni okunamadı: {e}")
        return "\n".join(parts)

    def _is_resume_card_selected(self, card: Locator) -> bool:
        """CV kartının halihazırda seçili olup olmadığını kontrol eder."""
        try:
            return bool(card.evaluate("""
                el => {
                    const cls = (el.className || '').toString().toLowerCase();
                    if (cls.includes('--selected') || cls.includes('is-selected')) return true;
                    if (el.getAttribute('aria-checked') === 'true' || el.getAttribute('aria-pressed') === 'true') return true;
                    const radio = el.querySelector("input[type='radio']");
                    if (radio && radio.checked) return true;
                    const roleRadio = el.querySelector("[role='radio'][aria-checked='true'], [aria-pressed='true']");
                    return !!roleRadio;
                }
            """))
        except Exception:
            return False

    def _find_resume_cards(self, dialog: Locator) -> List[Locator]:
        """Dialog içindeki kayıtlı CV kartlarını bulur."""
        cards = dialog.locator(", ".join(_RESUME_CARD_SELECTORS)).all()
        visible_cards = [c for c in cards if c.is_visible()]
        if visible_cards:
            return visible_cards

        # Yedek seçici: Resume/Özgeçmiş adımındaki radio veya [role='radio'] kapsayıcıları
        fallback_cards: List[Locator] = []
        seen_ids = set()
        candidates = dialog.locator("div, label, li").all()
        for el in candidates:
            try:
                if not el.is_visible():
                    continue
                is_card = el.evaluate("""
                    e => {
                        const txt = (e.innerText || '').toLowerCase();
                        const hasFileHint = txt.includes('.pdf') || txt.includes('.doc') || txt.includes('...') || txt.includes('…');
                        if (!hasFileHint) return false;
                        const radios = e.querySelectorAll("input[type='radio'], [role='radio']");
                        if (radios.length !== 1) return false;
                        if (e.querySelectorAll("div, li").length > 10) return false;
                        return true;
                    }
                """)
                if not is_card:
                    continue
                key = el.evaluate("e => e.innerText.trim()")
                if key and key not in seen_ids:
                    seen_ids.add(key)
                    fallback_cards.append(el)
            except Exception:
                continue
        return fallback_cards

    def _select_existing_resume(self, dialog: Locator, target_cv: Path) -> Tuple[bool, bool]:
        """
        LinkedIn'in Resume adımındaki kayıtlı CV kartlarından hedef PDF ile eşleşeni seçer.
        İndirme/silme butonlarına kesinlikle tıklamaz.

        Dönüş: (is_resume_step, selected)
        """
        cards = self._find_resume_cards(dialog)
        if not cards:
            return False, False

        for card in cards:
            card_text = self._collect_resume_card_text(card)
            if not _resume_name_matches(card_text, target_cv):
                continue

            if self._is_resume_card_selected(card):
                logger.info(f"[CV] LinkedIn'de zaten seçili: {target_cv.name}")
                return True, True

            clicked = False

            # 1. Kart içinde <input type="radio"> varsa label veya check ile seç
            radios = card.locator("input[type='radio']").all()
            if radios:
                radio = radios[0]
                r_id = radio.get_attribute("id") or ""
                if r_id:
                    lbl = _find_label_for(dialog, r_id)
                    if lbl.count() > 0 and lbl.is_visible() and not self._is_excluded_card_action(lbl):
                        try:
                            lbl.click(timeout=2500)
                            clicked = True
                        except Exception as e:
                            logger.debug(f"CV radio label tıklanamadı: {e}")
                if not clicked:
                    try:
                        radio.check(force=True, timeout=2500)
                        clicked = True
                    except Exception:
                        try:
                            radio.click(force=True, timeout=2500)
                            clicked = True
                        except Exception as e:
                            logger.debug(f"CV radio seçilemedi: {e}")

            # 2. [role='radio'] veya güvenli seçme butonu/label'ı
            if not clicked:
                role_radios = card.locator("[role='radio']").all()
                for rr in role_radios:
                    if rr.is_visible() and not self._is_excluded_card_action(rr):
                        try:
                            rr.click(timeout=2500)
                            clicked = True
                            break
                        except Exception as e:
                            logger.debug(f"CV role=radio tıklanamadı: {e}")

            if not clicked:
                for ctrl in card.locator("button, label").all():
                    if ctrl.is_visible() and not self._is_excluded_card_action(ctrl):
                        try:
                            ctrl.click(timeout=2500)
                            clicked = True
                            break
                        except Exception as e:
                            logger.debug(f"CV seçim kontrolü tıklanamadı: {e}")

            # 3. Dosya adı metin elemanına tıkla
            if not clicked:
                for name_el in card.locator(".jobs-document-upload-redesign-card__file-name, h3, span").all():
                    if name_el.is_visible() and not self._is_excluded_card_action(name_el):
                        if _resume_name_matches(name_el.inner_text() or "", target_cv):
                            try:
                                name_el.click(timeout=2500)
                                clicked = True
                                break
                            except Exception as e:
                                logger.debug(f"CV dosya adı tıklanamadı: {e}")

            if clicked:
                time.sleep(0.25)
                if self._is_resume_card_selected(card):
                    logger.info(f"[CV] LinkedIn kayıtlı CV seçildi: {target_cv.name}")
                    return True, True
                logger.warning(f"[CV] Kart tıklandı ancak seçili durum doğrulanamadı: {target_cv.name}")
                return True, False

        logger.warning(f"[CV] LinkedIn kayıtlı CV listesinde eşleşme bulunamadı: {target_cv.name}")
        return True, False

    def _sync_radio_or_checkbox_click(
        self,
        dialog: Locator,
        el: Locator,
        want_checked: bool = True,
        force_resync: bool = False,
    ) -> bool:
        """
        Radio/checkbox elemanını React/LinkedIn iç durumuyla senkronize edecek
        gerçek click olaylarıyla işaretler veya temizler.
        force_resync=True ise DOM'da zaten işaretli görünen elemanı sıfırlayıp
        gerçek click tetikler (LinkedIn'in 'Bu alanın doldurulması zorunludur' desync hatası için).
        """
        el_id = el.get_attribute("id") or ""
        lbl = _find_label_for(dialog, el_id) if el_id else None
        has_lbl = lbl is not None and lbl.count() > 0

        try:
            if has_lbl and lbl.is_visible():
                lbl.scroll_into_view_if_needed(timeout=2000)
            else:
                el.scroll_into_view_if_needed(timeout=2000)
        except Exception:
            pass

        try:
            cur_checked = el.is_checked()
        except Exception:
            cur_checked = False

        if cur_checked == want_checked and not force_resync:
            return True

        if force_resync and cur_checked == want_checked:
            try:
                el.evaluate(
                    "(node, target) => { node.checked = target; }",
                    not want_checked,
                )
            except Exception:
                pass

        # 1. İlişkili <label> üzerinden gerçek tıklama (React/Ember için en güvenilir)
        if has_lbl and lbl.is_visible():
            try:
                lbl.click(timeout=2500)
                if el.is_checked() == want_checked:
                    return True
            except Exception:
                pass

        # 2. Input üzerinde doğrudan force click (gerçek fare olayı zinciri)
        try:
            el.click(force=True, timeout=2500)
            if el.is_checked() == want_checked:
                return True
        except Exception:
            pass

        # 3. Label üzerinde force click
        if has_lbl:
            try:
                lbl.click(force=True, timeout=2500)
                if el.is_checked() == want_checked:
                    return True
            except Exception:
                pass

        # 4. JS e.click() (native checked setter + input/change yalnızca click değiştirmezse)
        try:
            el.evaluate("node => { node.click(); }")
            if el.is_checked() == want_checked:
                return True
        except Exception:
            pass

        try:
            el.evaluate(
                """(node, want) => {
                    const proto = HTMLInputElement.prototype;
                    const setter = Object.getOwnPropertyDescriptor(proto, 'checked')?.set;
                    if (setter) setter.call(node, want);
                    else node.checked = want;
                    node.dispatchEvent(new Event('click', {bubbles: true}));
                    node.dispatchEvent(new Event('input', {bubbles: true}));
                    node.dispatchEvent(new Event('change', {bubbles: true}));
                }""",
                want_checked,
            )
            return el.is_checked() == want_checked
        except Exception:
            return False

    def _resync_error_radios_and_checkboxes(self, dialog: Locator) -> bool:
        """
        Doğrulama hatası gösteren form bloklarındaki radio ve checkbox'ları
        gerçek click olayıyla yeniden senkronize eder.
        """
        resynced = False
        try:
            err_els = dialog.locator(
                ".artdeco-inline-feedback--error, "
                "[data-test-form-element-error-messages], "
                ".fb-dash-form-element__error-field, "
                "[role='alert']"
            ).all()
            seen_containers = set()
            for err in err_els:
                try:
                    if not err.is_visible():
                        continue
                    container = err.locator(
                        "xpath=ancestor::*[contains(@class,'fb-dash-form-element') or "
                        "contains(@class,'jobs-easy-apply-form-element') or self::fieldset][1]"
                    ).first
                    if container.count() == 0:
                        container = err.locator("xpath=..")
                    key = container.evaluate("el => el.innerText.slice(0, 120)")
                    if key in seen_containers:
                        continue
                    seen_containers.add(key)

                    radios = container.locator("input[type='radio']").all()
                    if radios:
                        checked_radios = [r for r in radios if r.is_checked()]
                        if checked_radios:
                            for r in checked_radios:
                                if self._sync_radio_or_checkbox_click(dialog, r, want_checked=True, force_resync=True):
                                    resynced = True
                        else:
                            if self._sync_radio_or_checkbox_click(dialog, radios[0], want_checked=True, force_resync=False):
                                resynced = True

                    for cb in container.locator("input[type='checkbox']").all():
                        if not cb.is_visible():
                            continue
                        cb_lbl = self._extract_label(dialog, cb).lower()
                        if any(w in cb_lbl for w in ("takip et", "takip edin", "follow", "haber almak için", "stay up to date")):
                            continue
                        if self._sync_radio_or_checkbox_click(dialog, cb, want_checked=True, force_resync=cb.is_checked()):
                            resynced = True
                except Exception:
                    continue
        except Exception as e:
            logger.debug(f"Radio/checkbox resync hatası: {e}")
        return resynced

    def _fill_step_inputs(
        self,
        dialog: Locator,
        cv_path: Optional[Path] = None,
        allow_cv_upload: Optional[bool] = None,
    ):
        """Mevcut form adımındaki boş input, radio ve select kutularını profil cevaplarıyla doldurur."""
        target_cv = cv_path or self.cv_path
        effective_allow_upload = self.allow_cv_upload if allow_cv_upload is None else allow_cv_upload
        try:
            # 1. Kayıtlı LinkedIn CV kartlarından eşleşeni seç (upload yapmadan)
            is_resume_step, resume_selected = self._select_existing_resume(dialog, target_cv)
            if is_resume_step and resume_selected:
                logger.debug(f"[CV] Mevcut kayıtlı CV kullanılıyor: {target_cv.name}")

            # 1b. Yalnızca izin verilmişse ve kayıtlı CV seçilemediyse dosya yükle
            if not resume_selected and effective_allow_upload and target_cv.exists():
                file_inputs = dialog.locator("input[type='file']").all()
                for fi in file_inputs:
                    try:
                        fi.set_input_files(str(target_cv))
                        time.sleep(1)
                    except Exception as e:
                        logger.warning(f"[CV] Dosya yükleme başarısız ({target_cv.name}): {e}")
            elif is_resume_step and not resume_selected and not effective_allow_upload:
                logger.warning(
                    f"[CV] Sıfır-upload modunda kayıtlı CV eşleşmedi; yeni dosya yüklenmedi: {target_cv.name}"
                )

            # 2. Radio Butonları (Evet/Hayır veya seçenekli sorular; CV kartları hariç)
            radios = dialog.locator("input[type='radio']").all()
            radio_groups = {}
            for r in radios:
                try:
                    in_resume_card = bool(r.evaluate(
                        "el => !!el.closest(\".jobs-document-upload-redesign-card__container, [class*='document-upload'], [class*='resume-card']\")"
                    ))
                    if in_resume_card:
                        continue
                except Exception:
                    pass
                name = r.get_attribute("name") or "default"
                radio_groups.setdefault(name, []).append(r)

            for name, group in radio_groups.items():
                first_r = group[0]
                question = ""
                try:
                    question = first_r.evaluate("""
                        el => {
                            const fs = el.closest('fieldset, .fb-dash-form-element, .jobs-easy-apply-form-element, [data-test-form-element]');
                            if (!fs) return '';
                            const candidates = fs.querySelectorAll('legend, [data-test-form-builder-radio-button-form-component__title], .fb-dash-form-element__label, h3, h4, span[aria-hidden="true"]');
                            for (const c of candidates) {
                                if (c.closest('label')) continue;
                                const t = (c.innerText || '').replace(/\\s+/g, ' ').trim();
                                if (t) return t;
                            }
                            return '';
                        }
                    """) or ""
                except Exception:
                    question = ""
                if not question:
                    question = self._extract_label(dialog, first_r)
                is_years = ApplicationGenerator.is_years_question(question)

                # Grup içindeki tüm radio seçeneklerinin etiketlerini topla
                radio_options = []
                checked_lbl = None
                for r in group:
                    r_id = r.get_attribute("id") or ""
                    r_lbl = ""
                    if r_id:
                        lbl = _find_label_for(dialog, r_id)
                        if lbl.count() > 0:
                            r_lbl = lbl.inner_text().strip()
                    if not r_lbl:
                        r_lbl = (r.get_attribute("value") or "").strip()
                    radio_options.append(r_lbl)
                    if r.is_checked():
                        checked_lbl = r_lbl

                needs_fill = (checked_lbl is None) or (is_years and ApplicationGenerator._is_zero_value(checked_lbl))
                if needs_fill:
                    opts_for_q = (
                        [o for o in radio_options if not ApplicationGenerator._is_zero_value(o)] or radio_options
                        if is_years
                        else radio_options
                    )
                    ans = self.generator.answer_form_question(question, opts_for_q) if question else "Evet"

                    clicked = False
                    match_idx = self._find_best_option_index(radio_options, ans, skip_zero=is_years)
                    candidate_indices = [match_idx] if match_idx is not None else []
                    for idx in candidate_indices:
                        if self._sync_radio_or_checkbox_click(dialog, group[idx], want_checked=True):
                            clicked = True
                            break

                    if not clicked:
                        # Yıl sorularında '0' olmayan ilk seçeneği tercih et
                        fallback_r = group[0]
                        if is_years:
                            for idx, r in enumerate(group):
                                if not ApplicationGenerator._is_zero_value(radio_options[idx]):
                                    fallback_r = r
                                    break
                        self._sync_radio_or_checkbox_click(dialog, fallback_r, want_checked=True)

            # 3. Metin, Sayı, tipsiz input ve Textarea kutuları
            inputs = dialog.locator("input[type='text'], input[type='number'], input:not([type]), textarea").all()
            for inp in inputs:
                try:
                    if not inp.is_visible():
                        continue
                    val = inp.input_value().strip()
                    inp_type = (inp.get_attribute("type") or "text").lower()
                    label = self._extract_label(dialog, inp)
                    is_years = ApplicationGenerator.is_years_question(label)
                    should_fill = (not val) or (
                        ApplicationGenerator._is_zero_value(val) and (is_years or inp_type == "number")
                    )
                    if should_fill:
                        answer = self.generator.answer_form_question(label)

                        # Sayısal alan veya deneyim yılı sorusu: sadece > 0 rakam doldur
                        if inp_type == "number" or is_years:
                            digits = re.findall(r'\d+', str(answer))
                            val_to_fill = digits[0] if (digits and int(digits[0]) > 0) else "1"
                        else:
                            val_to_fill = str(answer)

                        # Kullanıcı Kuralı: Hiçbir yetkinlik/deneyim sorusuna ASLA "0" girilemez! (min 1)
                        if ApplicationGenerator._is_zero_value(val_to_fill):
                            val_to_fill = "1"

                        inp.fill(val_to_fill, timeout=3000)
                        try:
                            inp.evaluate("el => { el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }")
                        except Exception:
                            pass

                        # LinkedIn şehir/lokasyon autocomplete (combobox / typeahead) seçimi
                        try:
                            role_attr = (inp.get_attribute("role") or "").lower()
                            ac_attr = (inp.get_attribute("aria-autocomplete") or "").strip()
                            if role_attr == "combobox" or ac_attr:
                                time.sleep(0.6)
                                opts = dialog.page.locator("[role='listbox'] [role='option'], .basic-typeahead__selectable").all()
                                visible_opts = [o for o in opts if o.is_visible()]
                                target_opt = None
                                val_l = normalize_tr(val_to_fill)
                                for o in visible_opts:
                                    if val_l and val_l in normalize_tr(o.inner_text() or ""):
                                        target_opt = o
                                        break
                                if target_opt is None and visible_opts:
                                    target_opt = visible_opts[0]
                                if target_opt is not None:
                                    target_opt.click(timeout=2000)
                        except Exception:
                            pass
                except Exception as e:
                    logger.debug(f"Input doldurma hatası: {e}")

            # 4. Dropdown / Select kutuları
            selects = dialog.locator("select").all()
            for sel in selects:
                try:
                    if not sel.is_visible():
                        continue
                    # Zaten geçerli bir seçim yapılmış mı kontrol et (LinkedIn'in otomatik seçtiği Turkey (+90) gibi alanları koru)
                    selected_text = ""
                    try:
                        selected_text = sel.evaluate("el => el.options && el.selectedIndex >= 0 ? el.options[el.selectedIndex].text.trim() : ''")
                    except Exception:
                        pass
                    selected_val = (sel.input_value() or "").strip()
                    label = self._extract_label(dialog, sel)
                    is_years = ApplicationGenerator.is_years_question(label)

                    is_placeholder = (
                        not selected_val or 
                        not selected_text or
                        any(ph in selected_text.lower() for ph in ["seçiniz", "seçin", "select an option", "choose", "belirleyin", "lütfen", "--", "select..."]) or
                        (is_years and ApplicationGenerator._is_zero_value(selected_text))
                    )

                    # Eğer zaten geçerli ve dolu bir seçim varsa dokunma (Andorra gibi yanlış atamaları önler)
                    if not is_placeholder:
                        continue

                    raw_options = [o.inner_text().strip() for o in sel.locator("option").all() if o.inner_text().strip()]
                    valid_options = [
                        o for o in raw_options
                        if not any(ph in o.lower() for ph in ["seçiniz", "seçin", "select an option", "choose", "belirleyin", "lütfen"])
                    ]
                    options_to_use = valid_options if valid_options else raw_options
                    if is_years and options_to_use:
                        non_zero = [o for o in options_to_use if not ApplicationGenerator._is_zero_value(o)]
                        if non_zero:
                            options_to_use = non_zero

                    if options_to_use:
                        ans = self.generator.answer_form_question(label, options_to_use)
                        selected = False
                        match_idx = self._find_best_option_index(options_to_use, ans, skip_zero=is_years)
                        if match_idx is not None:
                            try:
                                sel.select_option(label=options_to_use[match_idx], timeout=3000)
                                selected = True
                            except Exception:
                                pass
                        if not selected:
                            try:
                                sel.select_option(label=ans, timeout=3000)
                                selected = True
                            except Exception:
                                pass
                        if not selected and options_to_use:
                            try:
                                sel.select_option(label=options_to_use[0], timeout=3000)
                            except Exception:
                                pass

                        try:
                            sel.evaluate("el => el.dispatchEvent(new Event('change', {bubbles: true}))")
                        except Exception:
                            pass
                except Exception as e:
                    logger.debug(f"Select doldurma hatası: {e}")

            # 5. Checkbox (Onay / Şartlar ve Şirket Takip kutuları)
            follow_companies = self.generator.profile.get("preferences", {}).get("follow_companies_on_apply", False)
            checkboxes = dialog.locator("input[type='checkbox']").all()
            for cb in checkboxes:
                try:
                    if not cb.is_visible():
                        continue
                    cb_label = self._extract_label(dialog, cb).lower()
                    is_follow_cb = any(w in cb_label for w in ["takip et", "takip edin", "follow", "haber almak için", "stay up to date"])

                    if is_follow_cb:
                        # Şirket takip kutusu: Kullanıcı feed'ini temiz tutmak için varsayılan olarak tiki kaldır (uncheck)
                        if not follow_companies and cb.is_checked():
                            self._sync_radio_or_checkbox_click(dialog, cb, want_checked=False)
                    else:
                        # Şartlar, Gizlilik ve İzin kutuları: Başvurunun ilerlemesi için işaretle (check)
                        if not cb.is_checked():
                            self._sync_radio_or_checkbox_click(dialog, cb, want_checked=True)
                except Exception as e:
                    logger.debug(f"Checkbox doldurma hatası: {e}")

        except Exception as e:
            logger.debug(f"Input doldurma uyarısı: {e}")
