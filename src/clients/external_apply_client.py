import logging
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from playwright.sync_api import BrowserContext, Locator, Page, sync_playwright

from src.clients.easy_apply_client import (
    LinkedInEasyApplyClient,
    SESSION_STATE_FILE,
    _canonical_linkedin_url,
    is_valid_linkedin_url,
    prompt_with_timeout,
)
from src.core.application_generator import ApplicationGenerator
from src.core.cv_engine import CVEngine
from src.utils.config import CONFIRM_TIMEOUT_SECONDS, CV_PATH, TEMP_COVER_LETTER_DIR
from src.utils.text_norm import normalize_tr

logger = logging.getLogger(__name__)


def is_valid_http_url(url: str) -> bool:
    """Yalnızca geçerli http/https URL'lerine izin verir."""
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url.strip())
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def detect_ats_platform(url: str, html_hint: str = "") -> str:
    """URL ve isteğe bağlı HTML ipuçlarından ATS platformunu belirler."""
    u = (url or "").lower()
    h = (html_hint or "").lower()

    # Önce URL domain eşleşmesi (HTML içinde yanlış pozitif riskini önler)
    if "lever.co" in u or "jobs.lever.co" in u:
        return "lever"
    if "greenhouse.io" in u or "boards.greenhouse.io" in u:
        return "greenhouse"
    if "ashbyhq.com" in u or "jobs.ashbyhq.com" in u:
        return "ashby"
    if "workable.com" in u or "apply.workable.com" in u:
        return "workable"
    if "breezy.hr" in u:
        return "breezy"
    if "smartrecruiters.com" in u:
        return "smartrecruiters"
    if "bamboohr.com" in u:
        return "bamboohr"
    if "myworkdayjobs.com" in u or "workday.com" in u:
        return "workday"

    # Yalnızca URL domain eşleşmediyse spesifik HTML imzalarına bak
    if 'data-qa="btn-apply"' in h or "jobs.lever.co" in h:
        return "lever"
    if 'id="application_form"' in h and "greenhouse" in h:
        return "greenhouse"
    if "breezy" in h and "apply-to-position" in h:
        return "breezy"
    return "generic"


_CAPTCHA_SELECTORS = (
    'iframe[src*="recaptcha"]',
    'iframe[src*="hcaptcha"]',
    'iframe[src*="challenges.cloudflare.com"]',
    'iframe[src*="turnstile"]',
    'iframe[src*="arkoselabs"]',
    ".g-recaptcha",
    ".h-captcha",
    ".cf-turnstile",
    "[data-sitekey]",
)

_EXPIRED_PHRASES = (
    "no longer accepting applications",
    "not accepting applications",
    "job has expired",
    "position has been filled",
    "this job is no longer available",
    "this position is closed",
    "bu ilan artık yayında değil",
    "artık başvuru kabul etmiyor",
    "şu an başvuru kabul etmiyor",
    "başvuru kabul etmiyor",
    "başvuru kabul edilmiyor",
    "ilan süresi doldu",
)

_SUBMITTED_URL_TOKENS = (
    "/thanks",
    "/thank-you",
    "/thank_you",
    "/confirmation",
    "/submitted",
    "/success",
)

_SUBMITTED_PHRASES = (
    "application submitted",
    "thank you for applying",
    "thanks for applying",
    "application received",
    "we have received your application",
    "your application has been submitted",
    "başvurunuz alındı",
    "başvurunuz gönderildi",
    "başvurunuz için teşekkürler",
)


def detect_cover_letter_language(job_title: str, job_description: str = "", page_text: str = "") -> str:
    """İlan başlığı ve açıklamasına göre Cover Letter dilini ('tr' / 'en') belirler."""
    raw = f"{job_title or ''} {(job_description or '')[:800]} {(page_text or '')[:400]}"
    norm = normalize_tr(raw)
    tr_keywords = (
        "iş tanımı", "is tanimi", "aranan nitelikler", "başvuru", "basvuru",
        "deneyim", "şirket", "sirket", "ön yazı", "on yazi", "sorumluluklar",
        "pozisyon", "görev", "gorev", "aday", "çalışma", "calisma",
    )
    if any(kw in norm for kw in tr_keywords):
        return "tr"
    tr_chars = sum(1 for ch in raw if ch in "çğıöşüÇĞİÖŞÜ")
    return "tr" if tr_chars >= 4 else "en"


class ExternalApplyClient:
    """
    Harici ATS (Lever, Greenhouse, Ashby, Workable vb.) ve genel web başvuru formlarını
    cv_profile.yaml + seçili PDF CV ile dolduran Playwright istemcisi.
    CAPTCHA / anti-bot / üyelik duvarlarında asla bypass denemez; tarayıcıyı açık bırakır.
    """

    def __init__(
        self,
        cv_path: Path = CV_PATH,
        generator: Optional[ApplicationGenerator] = None,
        cv_engine: Optional[CVEngine] = None,
        cover_letter_dir: Path = TEMP_COVER_LETTER_DIR,
    ):
        self.cv_path = Path(cv_path)
        self.generator = generator or ApplicationGenerator()
        self.cv_engine = cv_engine
        self.cover_letter_dir = Path(cover_letter_dir)
        self._li_helper = LinkedInEasyApplyClient(
            cv_path=self.cv_path,
            app_generator=self.generator,
            allow_cv_upload=False,
        )

    def has_valid_session(self) -> bool:
        return SESSION_STATE_FILE.exists()

    def _candidate_fields(self) -> Dict[str, str]:
        pinfo = self.generator.profile.get("personal_info", {}) or {}
        full_name = str(pinfo.get("full_name", "") or "").strip()
        parts = full_name.split()
        first_name = parts[0] if parts else ""
        last_name = " ".join(parts[1:]) if len(parts) > 1 else ""
        city = str(pinfo.get("city", "") or "").strip()
        country = str(pinfo.get("country", "") or "").strip()
        location = f"{city}, {country}" if (city and country) else (city or country)

        current_company = str(pinfo.get("current_company", "") or "").strip()

        return {
            "full_name": full_name,
            "first_name": first_name,
            "last_name": last_name,
            "email": str(pinfo.get("email", "") or "").strip(),
            "phone": str(pinfo.get("phone", "") or "").strip(),
            "city": city,
            "country": country,
            "location": location,
            "linkedin": str(pinfo.get("linkedin", "") or "").strip(),
            "github": str(pinfo.get("github", "") or "").strip(),
            "portfolio": str(pinfo.get("portfolio", "") or "").strip(),
            "current_company": current_company,
        }

    def _detect_blockers(self, page: Page) -> Dict[str, Any]:
        """Süresi dolma, CAPTCHA/anti-bot veya üyelik duvarlarını tespit eder (asla tıklamaz)."""
        result = {"expired": False, "captcha": False, "login_wall": False, "reason": ""}

        try:
            body_text = (page.locator("body").inner_text(timeout=3000) or "").lower()
        except Exception:
            body_text = ""

        if any(ph in body_text for ph in _EXPIRED_PHRASES):
            result["expired"] = True
            result["reason"] = "Harici ilan artık başvuru kabul etmiyor."
            return result

        # CAPTCHA / anti-bot tespiti (KESİNLİKLE tıklama/bypass yok)
        for sel in _CAPTCHA_SELECTORS:
            try:
                loc = page.locator(sel)
                if loc.count() > 0:
                    for i in range(min(loc.count(), 3)):
                        item = loc.nth(i)
                        if item.is_visible():
                            result["captcha"] = True
                            result["reason"] = "CAPTCHA / insan doğrulaması tespit edildi (manuel tamamlama gerekiyor)."
                            return result
            except Exception:
                continue

        if any(ph in body_text for ph in (
            "verify you are human",
            "confirm you are human",
            "checking your browser",
            "there was an error verifying your application",
        )):
            result["captcha"] = True
            if "there was an error verifying your application" in body_text:
                result["reason"] = (
                    "Lever hCaptcha doğrulaması otomasyonlu Playwright tarayıcısını reddetti "
                    "(bu pencerede Submit kilitli kalabilir). "
                    f"Kendi normal tarayıcınızda açabilirsiniz: {page.url}"
                )
            else:
                result["reason"] = "Anti-bot / insan doğrulaması tespit edildi (manuel tamamlama gerekiyor)."
            return result

        # Üyelik / giriş duvarı tespiti (ör. Workday / Taleo)
        try:
            has_file_input = page.locator('input[type="file"]').count() > 0
            pwd_inputs = page.locator('input[type="password"]')
            has_visible_pwd = False
            for i in range(min(pwd_inputs.count(), 3)):
                if pwd_inputs.nth(i).is_visible():
                    has_visible_pwd = True
                    break
            if has_visible_pwd and not has_file_input:
                result["login_wall"] = True
                result["reason"] = "Site başvuru için üyelik / giriş istiyor (manuel tamamlama gerekiyor)."
                return result
        except Exception:
            pass

        return result

    def _resolve_external_page(self, context: BrowserContext, page: Page, job_url: str) -> Dict[str, Any]:
        """LinkedIn yönlendirmesini veya doğrudan harici URL'yi açıp hedef başvuru sayfasını döndürür."""
        if is_valid_linkedin_url(job_url):
            canonical_url = _canonical_linkedin_url(job_url)
            resp = page.goto(canonical_url, wait_until="domcontentloaded", timeout=30000)
            inspection = self._li_helper._inspect_job_page(page, response=resp)
            st = inspection.get("status")

            if st == "session_expired":
                return {"status": "session_expired", "reason": inspection.get("reason", "LinkedIn oturumu kapandı.")}
            if st == "already_applied":
                return {"status": "already_applied", "reason": inspection.get("reason", "Zaten başvurulmuş.")}
            if st == "expired":
                return {"status": "expired", "reason": inspection.get("reason", "İlan süresi dolmuş.")}
            if st == "rate_limited":
                return {"status": "rate_limited", "reason": inspection.get("reason", "LinkedIn hız sınırı.")}
            if st == "easy_apply":
                return {
                    "status": "is_easy_apply",
                    "reason": "Bu ilan LinkedIn Easy Apply destekliyor (Kanal 1 ile başvurulabilir).",
                }

            btn = inspection.get("button")
            if st != "no_easy_apply" or btn is None:
                return {"status": "no_external_link", "reason": "Harici başvuru butonu bulunamadı."}

            direct_href = ""
            try:
                raw_href = (btn.get_attribute("href") or "").strip()
                if is_valid_http_url(raw_href) and "linkedin.com" not in (urlparse(raw_href).hostname or "").lower():
                    direct_href = raw_href
            except Exception:
                direct_href = ""

            target_page: Optional[Page] = None
            try:
                with context.expect_page(timeout=8000) as new_page_info:
                    btn.click(timeout=5000)
                target_page = new_page_info.value
            except Exception:
                # Aynı sekmede yönlenmiş olabilir veya doğrudan href kullanılabilir
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=5000)
                except Exception:
                    pass
                cur_host = (urlparse(page.url or "").hostname or "").lower()
                if cur_host and "linkedin.com" not in cur_host:
                    target_page = page
                elif direct_href:
                    page.goto(direct_href, wait_until="domcontentloaded", timeout=30000)
                    target_page = page

            if target_page is None:
                return {"status": "no_external_link", "reason": "Harici siteye yönlendirme yakalanamadı."}

            try:
                target_page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass
            time.sleep(0.8)
            return {"status": "ok", "page": target_page}

        page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
        time.sleep(0.8)
        return {"status": "ok", "page": page}

    def _has_application_form(self, page: Page) -> bool:
        try:
            if page.locator('input[type="file"], input[type="email"], input[name="email"], input[name="name"]').count() > 0:
                return True
            inputs = page.locator('input[type="text"], input:not([type])')
            visible_count = 0
            for i in range(min(inputs.count(), 10)):
                if inputs.nth(i).is_visible():
                    visible_count += 1
                    if visible_count >= 3:
                        return True
        except Exception:
            pass
        return False

    def _extract_job_description(self, page: Page) -> str:
        """Form sayfasına geçmeden önce ilan açıklamasının temiz metnini (maks 1500 karakter) yakalar."""
        for sel in (".description", ".job-description", ".posting-page", "article", "main", "body"):
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    txt = " ".join((loc.inner_text(timeout=1500) or "").split())
                    if len(txt) >= 80:
                        return txt[:1500]
            except Exception:
                continue
        return ""

    def _navigate_to_form_if_needed(self, context: BrowserContext, page: Page) -> Tuple[Page, str]:
        """Çok adımlı yönlendirmelerde (maks 3 hop) 'Apply / Apply To Position' ile forma geçer."""
        cta_re = re.compile(
            r"^\s*(apply for this job|apply for this position|apply to position|apply to this position|"
            r"apply to this job|apply now|apply here|start application|apply|"
            r"başvur|ilana başvur|hemen başvur|pozisyona başvur)\s*$",
            re.IGNORECASE,
        )
        current_page = page
        captured_desc = ""

        for _ in range(3):
            if self._has_application_form(current_page):
                return current_page, captured_desc

            desc = self._extract_job_description(current_page)
            if desc and (not captured_desc or len(desc) > len(captured_desc)):
                captured_desc = desc

            clicked = False
            candidates = current_page.locator("a, button")
            count = min(candidates.count(), 80)
            for i in range(count):
                el = candidates.nth(i)
                try:
                    if not el.is_visible():
                        continue
                    txt = " ".join((el.inner_text(timeout=1000) or "").split())
                    tl = txt.lower()
                    if not txt or any(bad in tl for bad in ("linkedin", "indeed", "google", "sign in", "log in", "create account")):
                        continue
                    if not cta_re.match(txt):
                        continue

                    try:
                        with context.expect_page(timeout=2500) as new_page_info:
                            el.click(timeout=4000)
                        new_page = new_page_info.value
                        try:
                            new_page.wait_for_load_state("domcontentloaded", timeout=15000)
                        except Exception:
                            pass
                        time.sleep(0.8)
                        current_page = new_page
                    except Exception:
                        try:
                            current_page.wait_for_load_state("domcontentloaded", timeout=8000)
                        except Exception:
                            pass
                        time.sleep(0.8)
                    clicked = True
                    break
                except Exception:
                    continue

            if not clicked:
                break

        return current_page, captured_desc

    def _extract_field_context(self, page: Page, el: Locator) -> Dict[str, Any]:
        """Tek JS çağrısıyla form alanının etiket, ad, tip ve zorunluluk bilgisini çıkarır."""
        try:
            return el.evaluate("""
                (node) => {
                    const clean = (s) => (s || '').replace(/\\s+/g, ' ').trim();
                    const name = node.getAttribute('name') || '';
                    const id = node.getAttribute('id') || '';
                    const type = (node.getAttribute('type') || node.tagName.toLowerCase() || '').toLowerCase();
                    const placeholder = node.getAttribute('placeholder') || '';
                    const ariaLabel = node.getAttribute('aria-label') || '';

                    let label = '';
                    if (id) {
                        const lbl = document.querySelector(`label[for="${CSS.escape(id)}"]`);
                        if (lbl) label = clean(lbl.innerText);
                    }
                    if (!label) {
                        const wrap = node.closest('label');
                        if (wrap) {
                            const clone = wrap.cloneNode(true);
                            clone.querySelectorAll('input, textarea, select, button').forEach((c) => c.remove());
                            label = clean(clone.innerText);
                        }
                    }
                    if (!label) {
                        const row = node.closest('.application-question, .question, .section, section, .field, .form-group, fieldset, li, [data-field]');
                        if (row) {
                            const lbl = row.querySelector('.application-label, label, legend, h2, h3, h4, .label, [class*="label"]');
                            if (lbl) label = clean(lbl.innerText);
                        }
                    }
                    if (!label && node.previousElementSibling) {
                        const prev = node.previousElementSibling;
                        if (['LABEL', 'SPAN', 'DIV', 'P', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6'].includes(prev.tagName)) {
                            const txt = clean(prev.innerText);
                            if (txt.length <= 120) label = txt;
                        }
                    }

                    const required = !!(
                        node.required ||
                        node.getAttribute('aria-required') === 'true' ||
                        (label && label.includes('*'))
                    );
                    const value = node.value || '';
                    return { name, id, type, placeholder, aria_label: ariaLabel, label, required, value };
                }
            """)
        except Exception:
            return {
                "name": "",
                "id": "",
                "type": "",
                "placeholder": "",
                "aria_label": "",
                "label": "",
                "required": False,
                "value": "",
            }

    def _match_profile_value(
        self,
        field_info: Dict[str, Any],
        cand: Dict[str, str],
        job_meta: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Optional[str], bool]:
        """
        Alan bilgisini aday profiline eşler.
        Dönüş: (değer_veya_None, opsiyonel_olduğu_için_atla_mı)
        """
        name = (field_info.get("name") or "").lower()
        fid = (field_info.get("id") or "").lower()
        ftype = (field_info.get("type") or "").lower()
        label = normalize_tr(field_info.get("label") or "")
        aria = normalize_tr(field_info.get("aria_label") or "")
        placeholder = normalize_tr(field_info.get("placeholder") or "")
        required = bool(field_info.get("required"))
        combined = f" {label} {aria} {name} {fid} {placeholder} "

        # Profilde karşılığı olmayan opsiyonel alanlar (boş bırak)
        if not required and any(tok in combined for tok in (
            "twitter", "x.com", "other website", "diger web", "pronoun", "preferred name",
            "middle name", "referred by", "facebook", "instagram", "dribbble", "behance",
        )):
            return None, True

        # Sosyal / portfolyo linkleri
        if "linkedin" in combined:
            return (cand["linkedin"] or None), not bool(cand["linkedin"]) and not required
        if "github" in combined:
            return (cand["github"] or None), not bool(cand["github"]) and not required
        if "portfolio" in combined or "portfolyo" in combined or (
            "website" in combined and "other website" not in combined
        ):
            return (cand["portfolio"] or None), not bool(cand["portfolio"]) and not required

        # İletişim
        if ftype == "email" or any(tok in combined for tok in ("e-mail", "email", "e-posta", "eposta")):
            return (cand["email"] or None), False
        if ftype == "tel" or any(tok in combined for tok in ("phone", "telefon", "mobile", "gsm")):
            return (cand["phone"] or None), False

        # Ad / Soyad / Tam Ad
        is_non_person_name = any(tok in combined for tok in ("company", "sirket", "org", "school", "okul", "university", "universite", "file", "dosya", "reference", "referans"))
        if any(tok in combined for tok in ("first name", "first_name", "firstname", "fname", "given name", "given_name")):
            return (cand["first_name"] or None), False
        if any(tok in combined for tok in ("last name", "last_name", "lastname", "lname", "family name", "family_name", "surname", "soyad")):
            return (cand["last_name"] or None), False
        if "adiniz" in combined and "soyad" not in combined and not is_non_person_name:
            return (cand["first_name"] or None), False
        if any(tok in combined for tok in ("full name", "fullname", "ad soyad", "adiniz soyadiniz", "isim soyisim", "your name")) and not is_non_person_name:
            return (cand["full_name"] or None), False
        if name == "name" and not is_non_person_name:
            return (cand["full_name"] or None), False

        # Şirket / Konum / Ülke
        if any(tok in combined for tok in ("current company", "mevcut sirket", "calistiginiz sirket", "current employer")) or name == "org":
            if cand["current_company"]:
                return cand["current_company"], False
            return None, not required
        if any(tok in combined for tok in ("current location", "location", "konum")):
            return (cand["location"] or cand["city"] or None), not required and not bool(cand["location"])
        if any(tok in combined for tok in ("city", "sehir")) and "university" not in combined:
            return (cand["city"] or None), not required and not bool(cand["city"])
        if any(tok in combined for tok in ("country", "ulke")):
            return (cand["country"] or None), not required and not bool(cand["country"])

        return None, False

    def _wait_for_resume_parse(self, page: Page, timeout_s: float = 6.0) -> None:
        """Lever/Ashby gibi asenkron CV parser'ların alanları doldurmasını bekler."""
        start = time.monotonic()
        while (time.monotonic() - start) < timeout_s:
            try:
                state = page.evaluate("""
                    () => {
                        const isVis = (el) => {
                            if (!el) return false;
                            const s = window.getComputedStyle(el);
                            const r = el.getBoundingClientRect();
                            return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0;
                        };
                        let working = false;
                        let done = false;
                        for (const el of document.querySelectorAll('.resume-upload-working, [class*="analyzing"], [class*="parsing"]')) {
                            if (isVis(el)) { working = true; break; }
                        }
                        for (const el of document.querySelectorAll('.resume-upload-success, [class*="upload-success"]')) {
                            if (isVis(el)) { done = true; break; }
                        }
                        if (!working || !done) {
                            const body = (document.body.innerText || '').toLowerCase();
                            if (!working && (body.includes('analyzing...') || body.includes('uploading resume') || body.includes('parsing resume'))) {
                                working = true;
                            }
                            if (!done && body.includes('success!')) {
                                done = true;
                            }
                        }
                        return { working, done };
                    }
                """)
            except Exception:
                return

            if state.get("done"):
                time.sleep(0.4)
                return
            if not state.get("working") and (time.monotonic() - start) >= 1.5:
                return
            time.sleep(0.35)

    def _clear_unwanted_current_company(self, page: Page, cand: Dict[str, str]) -> None:
        """Profilde mevcut şirket yoksa asenkron CV parser'ın yazdığı Current company alanını temizler."""
        if cand.get("current_company"):
            return
        inputs = page.locator("input")
        for i in range(inputs.count()):
            el = inputs.nth(i)
            try:
                if not el.is_visible() or not el.is_enabled():
                    continue
                ctx = self._extract_field_context(page, el)
                if ctx["required"] or ctx["type"] in ("hidden", "file", "checkbox", "radio", "submit", "button", "password"):
                    continue
                combined_meta = normalize_tr(f"{ctx['label']} {ctx['aria_label']} {ctx['name']} {ctx['id']}")
                is_current_company = (
                    ctx["name"].lower() == "org"
                    or any(tok in combined_meta for tok in (
                        "current company", "mevcut sirket", "calistiginiz sirket", "current employer",
                    ))
                )
                if is_current_company and (el.input_value(timeout=1500) or "").strip():
                    el.fill("", timeout=3000)
            except Exception:
                continue

    def _fill_external_form(
        self,
        page: Page,
        cv_path: Path,
        ats: str,
        job_meta: Optional[Dict[str, Any]] = None,
        job_description: str = "",
        cover_letter_pdf: Optional[Path] = None,
        cover_letter_text: str = "",
    ) -> Dict[str, Any]:
        cand = self._candidate_fields()
        cv_uploaded = False
        cover_letter_uploaded = False
        filled_count = 0
        missing_required: List[str] = []

        # 1) Önce CV (ve varsa Cover Letter PDF) yükle (oto-parser sonraki alanlarımızı ezmesin)
        file_inputs = page.locator('input[type="file"]')
        for i in range(file_inputs.count()):
            f_el = file_inputs.nth(i)
            ctx = self._extract_field_context(page, f_el)
            meta = normalize_tr(f"{ctx['name']} {ctx['id']} {ctx['label']} {ctx['aria_label']}")
            is_cover_only = ("cover" in meta or "on yazi" in meta) and "resume" not in meta and "cv" not in meta
            if is_cover_only:
                if not cover_letter_uploaded and cover_letter_pdf and Path(cover_letter_pdf).exists():
                    try:
                        f_el.set_input_files(str(Path(cover_letter_pdf).resolve()))
                        cover_letter_uploaded = True
                    except Exception as e:
                        logger.debug(f"Cover Letter PDF yüklenemedi: {e}")
                continue
            if not cv_uploaded and cv_path.exists():
                try:
                    f_el.set_input_files(str(cv_path.resolve()))
                    cv_uploaded = True
                    self._wait_for_resume_parse(page)
                except Exception as e:
                    logger.debug(f"CV dosyası yüklenemedi: {e}")

        # 2) Text / email / tel / url / number / textarea alanları
        inputs = page.locator("input, textarea")
        skip_types = {"hidden", "file", "checkbox", "radio", "submit", "button", "password", "search", "image", "reset"}
        for i in range(inputs.count()):
            el = inputs.nth(i)
            try:
                if not el.is_visible() or not el.is_enabled():
                    continue
                ctx = self._extract_field_context(page, el)
                if ctx["type"] in skip_types:
                    continue

                tag = ctx["type"]
                label_text = ctx["label"] or ctx["placeholder"] or ctx["aria_label"] or ctx["name"]
                direct_val, skip_optional = self._match_profile_value(ctx, cand, job_meta)

                if direct_val:
                    el.fill(direct_val, timeout=3000)
                    filled_count += 1
                    continue

                if skip_optional:
                    combined_meta = normalize_tr(f"{ctx['label']} {ctx['aria_label']} {ctx['name']} {ctx['id']}")
                    is_current_company = (
                        ctx["name"].lower() == "org"
                        or any(tok in combined_meta for tok in (
                            "current company", "mevcut sirket", "calistiginiz sirket", "current employer",
                        ))
                    )
                    if is_current_company and not cand["current_company"] and str(ctx.get("value") or "").strip():
                        el.fill("", timeout=3000)
                    continue

                cur_val = str(ctx.get("value") or "").strip()
                is_years = self.generator.is_years_question(label_text)
                is_salary = self.generator.is_salary_question(label_text)
                is_zero = cur_val in ("0", "0.0")

                if tag == "textarea":
                    cover_signal = normalize_tr(f"{label_text} {ctx['name']} {ctx['id']} {ctx['placeholder']}")
                    wants_cover = any(k in cover_signal for k in (
                        "cover letter", "cover_letter", "coverletter", "cover-letter",
                        "on yazi", "why do you", "neden biz", "motivation", "about yourself",
                    ))
                    if (ctx["required"] or wants_cover) and not cur_val:
                        if cover_letter_text:
                            letter = cover_letter_text
                        else:
                            title = str((job_meta or {}).get("title") or "")
                            company = str((job_meta or {}).get("company") or "")
                            lang = detect_cover_letter_language(title, job_description, label_text)
                            if self.generator.client is not None:
                                print("  [AI] Gemini ile Cover Letter üretiliyor...")
                            else:
                                print("  [BİLGİ] Gemini istemcisi aktif değil; şablon Cover Letter kullanılıyor.")
                            letter = self.generator.generate_cover_letter(
                                title,
                                company,
                                job_description=job_description,
                                language=lang,
                            )
                        if letter:
                            el.fill(letter, timeout=3000)
                            filled_count += 1
                        elif ctx["required"]:
                            missing_required.append(label_text)
                elif ctx["required"] or is_years or is_salary:
                    if not cur_val or (is_years and is_zero):
                        ans = self.generator.answer_form_question(label_text)
                        if ans:
                            el.fill(str(ans), timeout=3000)
                            filled_count += 1
                        elif ctx["required"]:
                            missing_required.append(label_text)
            except Exception as e:
                logger.debug(f"Harici input doldurma hatası: {e}")

        # 3) Select dropdown alanları
        selects = page.locator("select")
        for i in range(selects.count()):
            sel = selects.nth(i)
            try:
                if not sel.is_visible() or not sel.is_enabled():
                    continue
                ctx = self._extract_field_context(page, sel)
                opts = sel.evaluate("""
                    (s) => Array.from(s.options).map(o => ({
                        value: o.value,
                        text: (o.textContent || '').trim(),
                        selected: o.selected,
                        disabled: o.disabled,
                    }))
                """)
                usable = [o for o in opts if not o["disabled"] and o["value"] and o["text"].lower() not in ("select...", "select", "choose...", "seçiniz", "--")]
                selected_opt = next((o for o in opts if o["selected"]), None)
                has_placeholder = selected_opt is None or not selected_opt["value"]
                if not usable or (not ctx["required"] and not has_placeholder):
                    continue
                if not has_placeholder:
                    continue

                label_text = ctx["label"] or ctx["aria_label"] or ctx["name"]
                lbl_norm = normalize_tr(label_text)
                texts = [o["text"] for o in usable]
                chosen_text = ""
                if any(k in lbl_norm for k in ("country", "ulke")):
                    chosen_text = self.generator._match_option(texts, [cand["country"].lower(), "turkey", "türkiye"])
                elif any(k in lbl_norm for k in ("city", "sehir")):
                    chosen_text = self.generator._match_option(texts, [cand["city"].lower(), "ankara"])
                elif ctx["required"]:
                    chosen_text = self.generator.answer_form_question(label_text, options=texts)

                if chosen_text:
                    match = next((o for o in usable if o["text"] == chosen_text), None)
                    if match:
                        sel.select_option(value=match["value"], timeout=3000)
                        filled_count += 1
            except Exception as e:
                logger.debug(f"Harici select doldurma hatası: {e}")

        # 4) Radio grupları ve zorunlu onay kutucukları
        seen_radio_names = set()
        radios = page.locator('input[type="radio"]')
        for i in range(radios.count()):
            r = radios.nth(i)
            try:
                rname = r.get_attribute("name") or f"__radio_{i}"
                if rname in seen_radio_names:
                    continue
                seen_radio_names.add(rname)

                group = page.locator(f'input[type="radio"][name="{rname}"]') if not rname.startswith("__radio_") else r
                g_count = group.count()
                if g_count == 0:
                    continue

                already_checked = False
                options_info: List[Tuple[Locator, str]] = []
                is_req = False
                group_label = ""
                for gi in range(g_count):
                    g_el = group.nth(gi)
                    if g_el.is_checked():
                        already_checked = True
                    g_ctx = self._extract_field_context(page, g_el)
                    is_req = is_req or g_ctx["required"]
                    opt_txt = g_ctx["label"] or g_el.get_attribute("value") or ""
                    options_info.append((g_el, opt_txt))
                    if not group_label:
                        try:
                            group_label = g_el.evaluate("""
                                (node) => {
                                    const fs = node.closest('.question, .application-question, .section, section, .field, .form-group, fieldset, li');
                                    if (!fs) return '';
                                    const items = fs.querySelectorAll('legend, .application-label, .question-title, h2, h3, h4, p, .label');
                                    for (const item of items) {
                                        if (item.querySelector('input')) continue;
                                        const t = (item.innerText || '').replace(/\\s+/g, ' ').trim();
                                        if (t) return t;
                                    }
                                    return '';
                                }
                            """)
                        except Exception:
                            pass

                if "*" in (group_label or ""):
                    is_req = True

                if already_checked or not is_req or not options_info:
                    continue

                texts = [t for _, t in options_info if t]
                ans = self.generator.answer_form_question(group_label or rname, options=texts)
                target_el = next((el for el, txt in options_info if txt.lower() == ans.lower()), options_info[0][0])
                if self._li_helper._sync_radio_or_checkbox_click(page.locator("body"), target_el, want_checked=True):
                    filled_count += 1
            except Exception as e:
                logger.debug(f"Harici radio doldurma hatası: {e}")

        checkboxes = page.locator('input[type="checkbox"]')
        for i in range(checkboxes.count()):
            cb = checkboxes.nth(i)
            try:
                if not cb.is_enabled():
                    continue
                ctx = self._extract_field_context(page, cb)
                lbl_norm = normalize_tr(f"{ctx['label']} {ctx['aria_label']} {ctx['name']}")
                is_marketing = any(k in lbl_norm for k in ("newsletter", "marketing", "promotional", "bulten", "kampanya", "reklam", "updates about future"))
                if is_marketing:
                    continue
                is_consent = any(k in lbl_norm for k in (
                    "privacy", "gdpr", "kvkk", "terms", "consent", "agree", "acknowledge",
                    "certify", "policy", "kabul", "onay", "aydinlatma", "gizlilik", "okudum",
                ))
                if (ctx["required"] or is_consent) and not cb.is_checked():
                    if self._li_helper._sync_radio_or_checkbox_click(page.locator("body"), cb, want_checked=True):
                        filled_count += 1
            except Exception as e:
                logger.debug(f"Harici checkbox doldurma hatası: {e}")

        # Asenkron CV parser gecikmeli olarak Current company alanını doldurduysa temizle
        self._clear_unwanted_current_company(page, cand)

        return {
            "cv_uploaded": cv_uploaded,
            "cover_letter_uploaded": cover_letter_uploaded,
            "filled_count": filled_count,
            "missing_required": missing_required,
        }

    def _find_submit_button(self, page: Page) -> Optional[Locator]:
        selectors = (
            '[data-qa="btn-submit"]',
            'button[type="submit"]',
            'input[type="submit"]',
            "button:has-text('Submit application')",
            "button:has-text('Submit Application')",
            "button:has-text('Başvuruyu Gönder')",
            "button:has-text('Submit')",
            "button:has-text('Gönder')",
        )
        for sel in selectors:
            loc = page.locator(sel)
            for i in range(min(loc.count(), 10)):
                el = loc.nth(i)
                try:
                    if not el.is_visible() or not el.is_enabled():
                        continue
                    txt = (el.inner_text(timeout=1000) or el.get_attribute("value") or "").lower()
                    if any(bad in txt for bad in ("linkedin", "indeed", "google", "cancel", "iptal", "save", "kaydet", "back", "geri", "search", "ara")):
                        continue
                    return el
                except Exception:
                    continue
        return None

    def _is_external_submitted(self, page: Page, before_url: str) -> bool:
        cur_url = (page.url or "").lower()
        if cur_url != (before_url or "").lower() and any(tok in cur_url for tok in _SUBMITTED_URL_TOKENS):
            return True
        try:
            body_text = (page.locator("body").inner_text(timeout=3000) or "").lower()
            if any(ph in body_text for ph in _SUBMITTED_PHRASES):
                return True
        except Exception:
            pass
        return False

    def _pause_for_manual_completion(
        self,
        reason: str,
        ats: str,
        external_url: str,
        cv_path: Optional[Path] = None,
        cover_letter_pdf: Optional[Path] = None,
    ) -> Dict[str, Any]:
        print("\n" + "!" * 52)
        print(f"  [MANUEL MÜDAHALE] {reason}")
        print(f"  Platform: {ats} | Tarayıcı açık bırakıldı.")
        if cv_path is not None:
            print(f"  Önerilen CV : {Path(cv_path).name} ({Path(cv_path).resolve()})")
        if cover_letter_pdf is not None:
            print(f"  Cover Letter: {Path(cover_letter_pdf).resolve()}")
        ans = input("  Başvuruyu tamamladıysanız ENTER'a basın (atlamak için 'H' yazın): ").strip().lower()
        if ans in ("h", "hayır", "hayir", "n", "no"):
            return {"success": False, "skipped": True, "ats": ats, "external_url": external_url, "reason": reason}
        return {"success": True, "manual_completed": True, "ats": ats, "external_url": external_url}

    def apply_to_job(
        self,
        job_url: str,
        cv_path: Optional[Path] = None,
        job_meta: Optional[Dict[str, Any]] = None,
        dry_run: bool = False,
        human_in_the_loop: bool = True,
        prompt_cover_letter_pdf: bool = False,
    ) -> Dict[str, Any]:
        if not is_valid_http_url(job_url):
            return {"success": False, "reason": "Geçersiz harici başvuru URL'si."}

        active_cv = Path(cv_path) if cv_path else self.cv_path
        browser = None
        context = None
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=False)
                ctx_kwargs: Dict[str, Any] = {
                    "viewport": {"width": 1280, "height": 860},
                    "locale": "tr-TR",
                }
                if SESSION_STATE_FILE.exists():
                    ctx_kwargs["storage_state"] = str(SESSION_STATE_FILE)
                context = browser.new_context(**ctx_kwargs)
                page = context.new_page()
                page.set_default_timeout(10000)

                resolved = self._resolve_external_page(context, page, job_url)
                st = resolved.get("status")
                if st == "session_expired":
                    return {"success": False, "session_expired": True, "reason": resolved.get("reason")}
                if st == "already_applied":
                    return {"success": False, "already_applied": True, "reason": resolved.get("reason")}
                if st == "expired":
                    return {"success": False, "is_expired": True, "reason": resolved.get("reason")}
                if st != "ok":
                    return {"success": False, "reason": resolved.get("reason", "Harici sayfa açılamadı.")}

                target_page, job_desc = self._navigate_to_form_if_needed(context, resolved["page"])
                ext_url = target_page.url or job_url
                try:
                    html_hint = target_page.content()[:20000]
                except Exception:
                    html_hint = ""
                ats = detect_ats_platform(ext_url, html_hint)
                print(f"  ATS: {ats} | URL: {ext_url[:80]}")

                blocker = self._detect_blockers(target_page)
                if blocker["expired"]:
                    return {"success": False, "is_expired": True, "ats": ats, "external_url": ext_url, "reason": blocker["reason"]}

                cover_letter_pdf: Optional[Path] = None
                cover_letter_text = ""
                if prompt_cover_letter_pdf and not dry_run:
                    ans_cl = input("  Bu ilan için Cover Letter PDF üretilsin mi? (E/H) [varsayılan H]: ").strip().lower()
                    if ans_cl in ("e", "evet", "y", "yes"):
                        title = str((job_meta or {}).get("title") or "")
                        company = str((job_meta or {}).get("company") or "")
                        lang = detect_cover_letter_language(title, job_desc)
                        if self.generator.client is not None:
                            print(f"  [AI] Gemini ile Cover Letter üretiliyor ({lang.upper()})...")
                        cover_letter_text = self.generator.generate_cover_letter(
                            title,
                            company,
                            job_description=job_desc,
                            language=lang,
                        )
                        if getattr(self.generator, "last_cover_letter_used_fallback", False):
                            print("  [UYARI] Gemini hız sınırı/hatası nedeniyle yedek şablondan Cover Letter üretildi.")
                        engine = self.cv_engine or CVEngine()
                        cover_letter_pdf = engine.generate_cover_letter_pdf(
                            body_text=cover_letter_text,
                            job_title=title,
                            company=company,
                            output_dir=self.cover_letter_dir,
                            language=lang,
                            clear_existing=True,
                            playwright_instance=p,
                        )
                        print(f"  ✓ Cover Letter PDF hazır: {cover_letter_pdf.resolve()}")

                if blocker["captcha"] or blocker["login_wall"]:
                    if dry_run:
                        return {"success": False, "ats": ats, "external_url": ext_url, "reason": blocker["reason"]}
                    return self._pause_for_manual_completion(
                        blocker["reason"], ats, ext_url, cv_path=active_cv, cover_letter_pdf=cover_letter_pdf
                    )

                fill_summary = self._fill_external_form(
                    target_page,
                    active_cv,
                    ats,
                    job_meta=job_meta,
                    job_description=job_desc,
                    cover_letter_pdf=cover_letter_pdf,
                    cover_letter_text=cover_letter_text,
                )
                submit_btn = self._find_submit_button(target_page)
                blocker_after = self._detect_blockers(target_page)

                if dry_run:
                    return {
                        "success": True,
                        "dry_run": True,
                        "ats": ats,
                        "external_url": ext_url,
                        **fill_summary,
                    }

                if blocker_after["captcha"] or blocker_after["login_wall"]:
                    return self._pause_for_manual_completion(
                        blocker_after["reason"], ats, ext_url, cv_path=active_cv, cover_letter_pdf=cover_letter_pdf
                    )
                if submit_btn is None:
                    return self._pause_for_manual_completion(
                        "Gönder (Submit) butonu otomatik bulunamadı.",
                        ats,
                        ext_url,
                        cv_path=active_cv,
                        cover_letter_pdf=cover_letter_pdf,
                    )
                if fill_summary["filled_count"] == 0 and not fill_summary["cv_uploaded"]:
                    return self._pause_for_manual_completion(
                        "Sayfada doldurulabilir form alanı bulunamadı.",
                        ats,
                        ext_url,
                        cv_path=active_cv,
                        cover_letter_pdf=cover_letter_pdf,
                    )

                cv_flag = "CV yüklendi" if fill_summary["cv_uploaded"] else "CV yüklenmedi"
                cl_flag = " | Cover Letter yüklendi" if fill_summary.get("cover_letter_uploaded") else ""
                print(f"  Doldurulan: {fill_summary['filled_count']} alan | {cv_flag}{cl_flag}")

                if human_in_the_loop:
                    confirm = prompt_with_timeout(
                        f"  ✓ Harici form hazır ({ats}) — Gönderilsin mi? (E | H | B)",
                        timeout=CONFIRM_TIMEOUT_SECONDS,
                        default="e",
                    )
                    if confirm in ("h", "hayır", "hayir", "n", "no"):
                        return {"success": False, "cancelled": True, "ats": ats, "external_url": ext_url, "reason": "Kullanıcı iptal etti."}

                before_url = target_page.url or ""
                self._clear_unwanted_current_company(target_page, self._candidate_fields())
                submit_btn.click(timeout=5000)
                time.sleep(2.5)

                if self._is_external_submitted(target_page, before_url):
                    return {"success": True, "ats": ats, "external_url": target_page.url or ext_url}

                post_blocker = self._detect_blockers(target_page)
                reason = post_blocker["reason"] if post_blocker["reason"] else "Gönderim onayı doğrulanamadı (eksik/hatalı alan veya doğrulama olabilir)."
                return self._pause_for_manual_completion(
                    reason, ats, target_page.url or ext_url, cv_path=active_cv, cover_letter_pdf=cover_letter_pdf
                )
        except Exception as e:
            logger.error(f"Harici başvuru hatası: {e}")
            return {"success": False, "reason": f"Harici başvuru hatası: {e}"}
        finally:
            try:
                if context is not None:
                    context.close()
            except Exception:
                pass
            try:
                if browser is not None:
                    browser.close()
            except Exception:
                pass
