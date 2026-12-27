# main.py – Job Radar v1.0: Otonom Başvuru & Gmail Takip Pipeline

import time
import random
import re
from pathlib import Path

from src.clients.rss_sources import fetch_all_jobs as fetch_rss_jobs
from src.clients.kariyer_scraper import fetch_all_kariyer_jobs
from src.clients.jsearch_client import fetch_all_jsearch_jobs
from src.clients.linkedin_scraper import fetch_all_linkedin_jobs
from src.core.scorer import score_job
from src.clients.sheets_client import (
    _get_sheet, append_jobs, clear_unmarked_jobs, fix_sheet,
    get_eligible_jobs_for_application, update_job_status, get_applied_jobs
)
from src.clients.easy_apply_client import LinkedInEasyApplyClient, is_valid_linkedin_url, is_linkedin_job_url
from src.clients.external_apply_client import ExternalApplyClient, is_valid_http_url
from src.clients.email_client import EmailClient, extract_emails
from src.clients.gmail_tracker import GmailTracker
from src.core.email_classifier import EmailClassifier
from src.core.application_generator import ApplicationGenerator
from src.core.cv_engine import CVEngine, clear_temp_cover_letters
from src.utils.config import (
    MIN_APPLICATION_SCORE, MAX_APPLICATION_SCORE, MAX_APPLICATIONS_PER_RUN,
    DAILY_EASY_APPLY_LIMIT, DAILY_EASY_APPLY_RESET_HOUR,
    APPLICATION_DELAY_RANGE, CV_PATH, TEMP_COVER_LETTER_DIR,
    GMAIL_USER, GMAIL_APP_PASSWORD
)
from src.utils.quota import get_daily_easy_apply_status, record_easy_apply
from src.utils.text_norm import normalize_tr
from src.utils.logger import setup_logger

# Setup logger and fix Windows encoding
logger = setup_logger()


def print_job_summary(job):
    """Tek bir ilanın özetini konsola yazdırır."""
    score = job.get("total_score", 0)
    restricted = job.get("restricted", False)

    if restricted:
        indicator = "[XXX]"
    elif score >= 3.5:
        indicator = "[+++]"
    elif score >= 2.0:
        indicator = "[++ ]"
    else:
        indicator = "[+  ]"

    print(f"  {indicator} [{score:.1f}] {job['title']}")
    print(f"      Firma: {job.get('company', '-') or '-'}")
    print(f"      Alan: {job.get('field', '-')} | Lokasyon: {job.get('location', '-')} | Level: {job.get('level', '-')}")
    print(f"      Kaynak: {job.get('source', '-')}")
    if restricted:
        print(f"      ** KISITLI (ulke/vize) - Atlanacak **")
    print()


def show_menu():
    """İnteraktif menüyü gösterir ve kullanıcı seçimini döndürür."""
    print()
    print("=" * 55)
    print("  Job Radar v1.0 - Otonom Başvuru & Takip Sistemi")
    print("=" * 55)
    print()
    print("  [TARAMA & VERİ]")
    print("  1. Tam çalıştır (Tüm kaynakları tara -> Sheets'e yaz)")
    print("  2. Temiz çalıştır (İşaretlenmemişleri sil + Tüm kaynakları tara)")
    print("  3. API'siz çalıştır (LinkedIn + RSS, JSearch yok)")
    print("  4. Sadece API (JSearch)")
    print("  5. Dry Run (Konsola yazdır, Sheets'e yazma)")
    print("  6. Tabloyu Düzelt (Başlık/Sütun/Tarih/Smart Chips)")
    print()
    print("  [OTONOM BAŞVURU & TAKİP]")
    print("  7. LinkedIn Oturumu Aç (Tek seferlik session kaydet)")
    print("  8. Otonom Başvuru Yap (Easy Apply + E-Posta | Onaylı)")
    print("  9. E-posta Yanıtlarını Kontrol Et (Gmail IMAP Sync)")
    print("  10. Easy Apply Sınıflandır (Başvuru yapmaz -> Easy Apply Yok / Süre Bitti işaretler)")
    print("  11. Çıkış")
    print()

    valid_choices = [str(i) for i in range(1, 12)]
    while True:
        selection = input("  Seçiminiz (1-11): ").strip()
        if selection in valid_choices:
            return selection
        print("  Geçersiz seçim, lütfen tekrar deneyin.")


def run_pipeline(dry_run=False, clear=False, sources=None):
    """Ana veri toplama ve skorlama hattı."""
    if sources is None:
        sources = {"linkedin", "kariyer", "jsearch", "rss"}

    print()
    print("=" * 60)
    print("  Job Radar - Çok Kaynaklı Skor Pipeline")
    print(f"  Kaynaklar: {', '.join(sorted(sources))}")
    print("=" * 60)

    # -- 0. Sheet temizleme (yalnızca işaretlenmemiş ilanları sil, işaretlileri koru) --
    if clear and not dry_run:
        print("\n[INFO] İşaretlenmemiş eski ilanlar temizleniyor (işaretliler korunuyor)...\n")
        clear_unmarked_jobs()

    # -- 1. İlanları çek --
    all_jobs = []
    fetch_map = {
        "linkedin": fetch_all_linkedin_jobs,
        "kariyer": fetch_all_kariyer_jobs,
        "jsearch": fetch_all_jsearch_jobs,
        "rss": fetch_rss_jobs
    }

    for name, fetch_func in fetch_map.items():
        if name in sources:
            all_jobs.extend(fetch_func())

    if not all_jobs:
        print("[HATA] Hiç ilan bulunamadı.")
        return

    # -- 2. İlanları skorla --
    print("=" * 60)
    print("[INFO] İlanlar skorlanıyor...\n")
    scored_jobs = [score_job(job) for job in all_jobs]

    # -- 3. Sırala (Skora göre azalan) --
    scored_jobs.sort(key=lambda j: j.get("total_score", 0), reverse=True)

    # -- 4. Kısıtlı ve geçerli ayrımı --
    valid_jobs = [j for j in scored_jobs if not j.get("restricted", False)]
    restricted_jobs = [j for j in scored_jobs if j.get("restricted", False)]

    # -- 5. Önizleme --
    print("=" * 60)
    print(f"  EN İYİ İLANLAR (Toplam {len(valid_jobs)} geçerli, {len(restricted_jobs)} kısıtlı)")
    print("=" * 60)

    display_count = min(25, len(valid_jobs))
    for job in valid_jobs[:display_count]:
        print_job_summary(job)

    if len(valid_jobs) > display_count:
        print(f"  ... ve {len(valid_jobs) - display_count} ilan daha.\n")

    # -- 6. İstatistikler --
    high_score = [j for j in valid_jobs if j.get("total_score", 0) >= 3.5]
    mid_score = [j for j in valid_jobs if 2.0 <= j.get("total_score", 0) < 3.5]
    low_score = [j for j in valid_jobs if j.get("total_score", 0) < 2.0]

    source_counts = {}
    for j in valid_jobs:
        src = j.get("source", "?")
        source_counts[src] = source_counts.get(src, 0) + 1

    print("=" * 60)
    print("  ÖZET")
    print(f"     [+++] Yüksek skor (>=3.5): {len(high_score)} ilan")
    print(f"     [++ ] Orta skor (2.0-3.5): {len(mid_score)} ilan")
    print(f"     [+  ] Düşük skor (<2.0):   {len(low_score)} ilan")
    print(f"     [XXX] Kısıtlı (atlanan):   {len(restricted_jobs)} ilan")
    print()
    print("  KAYNAK BAZLI:")
    for src, count in sorted(source_counts.items(), key=lambda x: -x[1]):
        print(f"     {src}: {count} ilan")
    print("=" * 60)

    # -- 7. Google Sheets'e yaz --
    if dry_run:
        print("\n[!] DRY RUN modu - Google Sheets'e yazılmadı.")
    else:
        print("\n[INFO] Google Sheets'e yazılıyor...\n")
        added, duplicates = append_jobs(valid_jobs)
        print(f"\n  [OK] Eklenen: {added} | [DUP] Duplicate: {duplicates}")
        
        # -- 8. Otomatik Tablo Düzeltme --
        print("\n[INFO] Tablo otomatik düzeltiliyor (Format/Smart Chips)...\n")
        fix_sheet()

    print("\n[BİTTİ] Tamamlandı!\n")


def run_linkedin_login():
    """LinkedIn için tarayıcı açar ve tek seferlik session kaydeder."""
    client = LinkedInEasyApplyClient()
    client.save_session_interactively()


def _print_daily_limit_warning(used: int, limit: int, next_reset) -> None:
    print("\n" + "=" * 60)
    print(f"  [GÜNLÜK LİMİT] LinkedIn günlük Easy Apply kotasına ulaşıldı ({used}/{limit})!")
    print(f"  {limit + 1}. Easy Apply denenmeyecek.")
    print(f"  Kota sıfırlanma zamanı: {next_reset.strftime('%d.%m.%Y %H:%M')}")
    print("=" * 60)


def run_autonomous_applications():
    """
    Otonom Başvuru Yürütücüsü (LinkedIn Easy Apply + E-Posta).
    Human-in-the-loop: Kullanıcı onayıyla başvuruları tamamlar.
    """
    quota_status = get_daily_easy_apply_status()
    daily_ea_used = quota_status["used"]
    daily_ea_limit = quota_status["limit"]
    daily_ea_remaining = quota_status["remaining"]
    daily_next_reset = quota_status["next_reset"]

    print("\n" + "=" * 60)
    print("  Otonom Başvuru Pipeline (Human-in-the-Loop)")
    print("=" * 60)

    # Dinamik CV Motoru
    cv_engine = CVEngine()
    cv_mode_cfg = str(cv_engine.profile.get("cv_preferences", {}).get("mode") or "hybrid").strip().lower()
    if cv_mode_cfg == "catalog":
        print("  [BİLGİ] Dinamik CV Motoru aktif (Mod 1 Katalog Eşleme - LinkedIn kayıtlı CV seçimi, Sıfır Upload)")
    elif cv_mode_cfg == "tailored":
        print("  [BİLGİ] Dinamik CV Motoru aktif (Mod 2 İlana Özel Sıcak JIT PDF)")
    else:
        print("  [BİLGİ] Dinamik CV Motoru aktif (Hibrit: Mod 1 Katalog + Mod 2 JIT PDF)")
    print(f"  [BİLGİ] Varsayılan Skor Aralığı: {MIN_APPLICATION_SCORE} - {MAX_APPLICATION_SCORE}")
    print(f"  [BİLGİ] Güvenlik Kotası (Oturum başına): Maks {MAX_APPLICATIONS_PER_RUN} başvuru")
    print(
        f"  [BİLGİ] Günlük LinkedIn Easy Apply: {daily_ea_used}/{daily_ea_limit} "
        f"(Kalan: {daily_ea_remaining} | Sıfırlanma: {daily_next_reset.strftime('%d.%m %H:%M')})"
    )
    if daily_ea_remaining == 0:
        print("  [UYARI] Günlük LinkedIn Easy Apply limiti doldu! Yeni Easy Apply denenmeyecek.")
    print("=" * 60)

    # Kullanıcı isterse anlık özel skor aralığı belirleyebilir (örn: 3.0-4.5 veya sadece ENTER)
    range_input = input(f"  Başvurulacak Skor Aralığı [Min-Maks, varsayılan {MIN_APPLICATION_SCORE}-{MAX_APPLICATION_SCORE}]: ").strip()
    min_score = MIN_APPLICATION_SCORE
    max_score = MAX_APPLICATION_SCORE
    if range_input:
        try:
            # "3-4.5", "3 4.5" veya "3.0" formatlarını destekle
            parts = [p.strip().replace(",", ".") for p in re.split(r'[-–\s]+', range_input) if p.strip()]
            if len(parts) == 1:
                min_score = float(parts[0])
            elif len(parts) >= 2:
                min_score = float(parts[0])
                max_score = float(parts[1])
        except ValueError:
            print(f"  [UYARI] Geçersiz giriş, varsayılan ({min_score}-{max_score}) kullanılıyor.")

    if min_score > max_score:
        min_score, max_score = max_score, min_score

    print(f"  [FİLTRE] Hedef Skor Aralığı: {min_score:.1f} <= Skor <= {max_score:.1f}")

    print()
    print("  Hedef Başvuru Kanalı:")
    print("    1. Sadece LinkedIn Easy Apply [varsayılan]")
    print("    2. Sadece Harici Başvurular")
    channel_choice = input("  Kanal Seçimi (1-2) [varsayılan 1]: ").strip()
    if channel_choice not in ("1", "2"):
        channel_choice = "1"

    # --- Kanal 1: Sadece LinkedIn Easy Apply ---
    if channel_choice == "1":
        if daily_ea_used >= daily_ea_limit:
            _print_daily_limit_warning(daily_ea_used, daily_ea_limit, daily_next_reset)
            return

        eligible_jobs = get_eligible_jobs_for_application(
            min_score=min_score,
            max_score=max_score,
            include_easy_apply_yok=False,
        )
        eligible_jobs = [j for j in eligible_jobs if is_linkedin_job_url(j.get("link", ""))]
        if not eligible_jobs:
            print("\n  [BİLGİ] LinkedIn Easy Apply için uygun yeni ilan bulunamadı.")
            print(f"  (Tabloda {min_score:.1f} - {max_score:.1f} aralığındaki tüm uygun ilanlara başvurulmuş olabilir).")
            return
        print(f"  [FİLTRE] Sadece LinkedIn Easy Apply seçildi ({len(eligible_jobs)} ilan).")
    # --- Kanal 2: Sadece Harici Başvurular (ATS / Easy Apply Yok / Harici URL) ---
    else:
        eligible_jobs = get_eligible_jobs_for_application(
            min_score=min_score,
            max_score=max_score,
            include_easy_apply_yok=True,
        )
        eligible_jobs = [
            j for j in eligible_jobs
            if (
                is_linkedin_job_url(j.get("link", ""))
                and str(j.get("status", "")).strip().lower() == "easy apply yok"
            )
            or (
                not is_valid_linkedin_url(j.get("link", ""))
                and is_valid_http_url(j.get("link", ""))
            )
        ]
        if not eligible_jobs:
            print("\n  [BİLGİ] Harici başvuru için uygun ilan bulunamadı.")
            print(f"  (Tabloda {min_score:.1f} - {max_score:.1f} aralığında 'Easy Apply Yok' veya harici linkli ilan yok).")
            return
        print(f"  [FİLTRE] Sadece Harici Başvurular seçildi ({len(eligible_jobs)} ilan).")

    # Skora göre azalan sırala (en yüksek skorlu ilanlar ilk sıraya)
    eligible_jobs.sort(key=lambda x: x.get("score", 0), reverse=True)

    print(f"\n  [BULUNDU] {len(eligible_jobs)} adet başvuruya uygun ilan mevcut.")
    print(f"  [KOTA] Bu oturumda {MAX_APPLICATIONS_PER_RUN} başarılı başvuruya ulaşılana kadar ilanlar taranacak.\n")

    easy_client = LinkedInEasyApplyClient(cv_path=CV_PATH, allow_cv_upload=False) if channel_choice == "1" else None
    external_client = None
    if channel_choice == "2":
        clear_temp_cover_letters(TEMP_COVER_LETTER_DIR)
        external_client = ExternalApplyClient(
            cv_path=CV_PATH,
            cv_engine=cv_engine,
            cover_letter_dir=TEMP_COVER_LETTER_DIR,
        )

    successful_count = 0

    try:
        for idx, job in enumerate(eligible_jobs, 1):
            if successful_count >= MAX_APPLICATIONS_PER_RUN:
                break

            print("\n" + "─" * 56)
            print(f"  [{idx}/{len(eligible_jobs)} | Başarılı: {successful_count}/{MAX_APPLICATIONS_PER_RUN}] {job['title']} — {job['company']} ({job['score']:.1f})")

            # Dinamik CV Çözümleme (Mod 1 Katalog veya Mod 2 Sıcak JIT PDF)
            selected_cv, cv_mode, cv_reason = cv_engine.resolve_cv_for_job(job)
            if channel_choice == "2":
                print(f"  Önerilen CV : {selected_cv.name}")
                print(f"  CV Yolu     : {selected_cv.resolve()}")
                print(f"  Gerekçe     : {cv_reason}")
            else:
                print(f"  CV: {selected_cv.name}")

            link = job.get("link", "")
            applied = False

            # --- Kanal 1: LinkedIn Easy Apply ---
            if channel_choice == "1":
                if daily_ea_used >= daily_ea_limit:
                    _print_daily_limit_warning(daily_ea_used, daily_ea_limit, daily_next_reset)
                    break

                if not easy_client.has_valid_session():
                    print("  [UYARI] LinkedIn session dosyası bulunamadı. Lütfen önce Menü 7'den oturum açın.")
                    break

                result = easy_client.apply_to_job(job["link"], dry_run=False, human_in_the_loop=True, cv_path=selected_cv)

                if result.get("success") and not result.get("dry_run"):
                    daily_ea_used += 1
                    record_easy_apply(min_window_count=daily_ea_used)
                    if update_job_status(job["row_idx"], "Başvuruldu"):
                        print(f"  ✓ Başvuruldu (Satır {job['row_idx']} güncellendi | Günlük EA: {daily_ea_used}/{daily_ea_limit})")
                    else:
                        print(f"  ⚠ Başvuruldu ama Sheets güncellenemedi (Satır {job['row_idx']} | Günlük EA: {daily_ea_used}/{daily_ea_limit})")
                    applied = True
                    successful_count += 1
                    if daily_ea_used >= daily_ea_limit:
                        _print_daily_limit_warning(daily_ea_used, daily_ea_limit, daily_next_reset)
                        break
                elif result.get("already_applied"):
                    if update_job_status(job["row_idx"], "Başvuruldu"):
                        print("  • Zaten başvurulmuş → 'Başvuruldu' işaretlendi (kotadan düşülmedi)")
                    else:
                        print(f"  ⚠ Zaten başvurulmuş ama Sheets güncellenemedi (Satır {job['row_idx']})")
                elif result.get("is_expired"):
                    update_job_status(job["row_idx"], "Süre Bitti")
                    print("  • Süre Bitti olarak işaretlendi")
                elif result.get("no_easy_apply") or result.get("is_external"):
                    update_job_status(job["row_idx"], "Easy Apply Yok")
                    print("  • Easy Apply Yok olarak işaretlendi (kotadan düşülmedi)")
                elif result.get("session_expired"):
                    print(f"  [OTURUM BİTTİ] {result.get('reason')}")
                    break
                else:
                    print(f"  • Atlandı: {result.get('reason', 'Başvuru tamamlanamadı.')}")

            # --- Kanal 2: Harici Başvurular (ATS / Genel Form) ---
            else:
                if is_valid_linkedin_url(link) and not external_client.has_valid_session():
                    print("  [UYARI] LinkedIn yönlendirmesi için session dosyası bulunamadı. Lütfen önce Menü 7'den oturum açın.")
                    continue

                result = external_client.apply_to_job(
                    link,
                    cv_path=selected_cv,
                    job_meta=job,
                    dry_run=False,
                    human_in_the_loop=True,
                    prompt_cover_letter_pdf=True,
                )

                if result.get("success") and not result.get("dry_run"):
                    if update_job_status(job["row_idx"], "Başvuruldu"):
                        print(f"  ✓ Harici başvuru tamamlandı (Satır {job['row_idx']} güncellendi)")
                    else:
                        print(f"  ⚠ Harici başvuru tamamlandı ama Sheets güncellenemedi (Satır {job['row_idx']})")
                    applied = True
                    successful_count += 1
                elif result.get("already_applied"):
                    if update_job_status(job["row_idx"], "Başvuruldu"):
                        print("  • Zaten başvurulmuş → 'Başvuruldu' işaretlendi (kotadan düşülmedi)")
                    else:
                        print(f"  ⚠ Zaten başvurulmuş ama Sheets güncellenemedi (Satır {job['row_idx']})")
                elif result.get("is_expired"):
                    update_job_status(job["row_idx"], "Süre Bitti")
                    print("  • Süre Bitti olarak işaretlendi")
                elif result.get("session_expired"):
                    print(f"  [OTURUM BİTTİ] {result.get('reason')}")
                else:
                    print(f"  • Atlandı: {result.get('reason', 'Harici başvuru tamamlanamadı.')}")

            # Başvuru yapıldıysa human-like bekleme (LinkedIn güvenlik önlemi)
            if applied and successful_count < MAX_APPLICATIONS_PER_RUN and idx < len(eligible_jobs):
                delay = random.randint(APPLICATION_DELAY_RANGE[0], APPLICATION_DELAY_RANGE[1])
                for s in range(delay, 0, -1):
                    print(f"\r  Sonraki ilan için bekleniyor: {s:2d}s... ", end="", flush=True)
                    time.sleep(1)
                print("\r                                         \r", end="", flush=True)
    finally:
        if channel_choice == "2":
            removed_pdfs = clear_temp_cover_letters(TEMP_COVER_LETTER_DIR)
            if removed_pdfs > 0:
                print(f"\n  [TEMİZLİK] Geçici Cover Letter klasörü temizlendi ({removed_pdfs} PDF silindi).")

    print("\n" + "=" * 60)
    print(f"  Otonom Başvuru Oturumu Tamamlandı! Başarılı Başvuru: {successful_count}")
    print(f"  Günlük LinkedIn Easy Apply: {daily_ea_used}/{daily_ea_limit}")
    print("=" * 60 + "\n")


def run_gmail_sync():
    """
    Gmail IMAP kutusunu tarar, gelen e-postaları sınıflandırır
    ve Google Sheets'teki ilgili ilanların Durumunu günceller.
    """
    print("\n" + "=" * 60)
    print("  Gmail Yanıt Takip Motoru (IMAP Sync)")
    print("=" * 60)

    tracker = GmailTracker()
    if not tracker.is_configured():
        print("\n  [UYARI] Gmail Uygulama Şifresi (GMAIL_APP_PASSWORD) tanımlanmamış.")
        print("  Lütfen .env dosyasına GMAIL_USER ve 16 haneli GMAIL_APP_PASSWORD ekleyin.")
        return

    print("  [1/3] Son 30 güne ait e-postalar Gmail'den çekiliyor...")
    emails = tracker.fetch_recent_emails(days=30, limit=500)
    if not emails:
        print("  Gelen kutusunda taranacak e-posta bulunamadı.")
        print("=" * 60 + "\n")
        return

    applied_jobs = get_applied_jobs()
    print(f"  Taranan: {len(emails)} e-posta | Takip edilen başvuru: {len(applied_jobs)}\n")

    classifier = EmailClassifier()
    _tr_ascii = str.maketrans("çğıöşü", "cgiosu")
    _company_stopwords = {
        "a", "s", "as", "ltd", "sti", "inc", "llc", "corp", "gmbh", "co",
        "company", "sirketi", "anonim", "sanayi", "ticaret", "bilisim",
        "teknoloji", "teknolojileri", "enerji", "yazilim", "danismanlik",
        "hizmetleri", "savunma", "group", "holding", "turkiye", "turkey",
    }

    def _fold(val: str) -> str:
        return normalize_tr(val or "").translate(_tr_ascii).strip()

    def _core_company_tokens(val: str) -> set:
        return {
            tok for tok in re.findall(r"[a-z0-9]+", _fold(val))
            if len(tok) >= 3 and tok not in _company_stopwords
        }

    interviews = []
    updated_items = []
    failed_updates = []
    unmatched_items = []
    already_synced_count = 0

    for em in emails:
        result = classifier.classify_email(em)
        status = result.get("status")

        if status not in ("Mülakat", "Reddedildi"):
            continue

        detected_company_raw = result.get("extracted_company", "") or "Firma Bilinmiyor"
        detected_company = _fold(result.get("extracted_company", ""))
        subject = (em.get("subject") or "").strip()
        norm_subject = _fold(subject)
        norm_body = _fold(em.get("body", ""))
        subject_words = set(re.findall(r"\w+", norm_subject))

        def _title_overlap(j):
            t_words = set(re.findall(r"\w+", _fold(j.get("title", ""))))
            return len(t_words & subject_words)

        # 1) Türkçe İ/I/ı/ç/ğ/ö/ş/ü uyumlu alt-metin eşleştirmesi
        candidates = []
        if detected_company and len(detected_company) >= 3:
            for job in applied_jobs:
                job_comp = _fold(job.get("company", ""))
                if len(job_comp) >= 3 and (detected_company in job_comp or job_comp in detected_company):
                    candidates.append(job)

        # 2) Konu veya gövdede şirket adı araması
        if not candidates:
            for job in applied_jobs:
                job_comp = _fold(job.get("company", ""))
                if len(job_comp) >= 4 and (job_comp in norm_subject or job_comp in norm_body):
                    candidates.append(job)

        # 3) Çekirdek şirket kelimesi eşleştirmesi (örn. 'Astor Enerji' <-> 'ASTOR A.Ş.')
        if not candidates:
            det_tokens = _core_company_tokens(detected_company)
            for job in applied_jobs:
                job_tokens = _core_company_tokens(job.get("company", ""))
                shared = det_tokens & job_tokens
                if not shared:
                    continue
                if len(shared) >= 2:
                    candidates.append(job)
                else:
                    tok = next(iter(shared))
                    if len(tok) >= 4 and (_title_overlap(job) >= 1 or tok in norm_subject):
                        candidates.append(job)

        matched_job = max(candidates, key=_title_overlap) if candidates else None
        sheet_status = "Favori" if status == "Mülakat" else status

        if not matched_job:
            unmatched_items.append((status, detected_company_raw, subject[:70]))
            continue

        row_idx = matched_job["row_idx"]
        curr_status = matched_job["status"]
        if curr_status == sheet_status:
            already_synced_count += 1
            continue

        if update_job_status(row_idx, sheet_status):
            matched_job["status"] = sheet_status
            if status == "Mülakat":
                interviews.append((matched_job["company"], matched_job["title"], row_idx, sheet_status))
            else:
                updated_items.append((sheet_status, matched_job["company"], matched_job["title"], row_idx))
        else:
            failed_updates.append((sheet_status, matched_job["company"], row_idx))

    if interviews:
        print(f"  ★ Mülakat / Değerlendirme ({len(interviews)}):")
        for comp, title, row_idx, s_status in interviews:
            print(f"    • {comp} — {title[:50]} (Satır {row_idx} -> {s_status})")
        print()

    if updated_items:
        print(f"  ✓ Güncellenenler ({len(updated_items)}):")
        for s_status, comp, title, row_idx in updated_items:
            print(f"    • [{s_status}] {comp} — {title[:50]} (Satır {row_idx})")
        print()

    if failed_updates:
        print(f"  ✗ Güncellenemeyenler ({len(failed_updates)}):")
        for s_status, comp, row_idx in failed_updates:
            print(f"    • [{s_status}] {comp} (Satır {row_idx})")
        print()

    if unmatched_items:
        print(f"  • Eşleşmeyen Yanıtlar ({len(unmatched_items)}):")
        for st_label, comp, subj in unmatched_items:
            print(f"    • [{st_label}] {comp} — {subj}")
        print()

    rate_limited = getattr(classifier, "rate_limited_count", 0)
    llm_errors = getattr(classifier, "llm_error_count", 0)
    if rate_limited:
        print(f"  ⚠ Uyarı: Gemini ücretsiz hız sınırına (429) ulaşıldı; {rate_limited} e-posta LLM ile incelenemedi.\n")
    if llm_errors:
        print(f"  ⚠ Uyarı: {llm_errors} e-posta LLM hatası nedeniyle atlandı.\n")

    total_updated = len(interviews) + len(updated_items)
    if total_updated == 0 and not unmatched_items and not failed_updates:
        print("  Yeni yanıt veya güncellenecek kayıt bulunamadı.\n")

    print("-" * 60)
    print(
        f"  Özet: {total_updated} güncellendi | {len(interviews)} mülakat | "
        f"{already_synced_count} zaten güncel | {len(unmatched_items)} eşleşmedi"
    )
    print("=" * 60 + "\n")


def run_easy_apply_classifier():
    """
    Başvuru yapmadan tablodaki LinkedIn ilanlarını tek tarayıcı oturumunda tarar;
    Easy Apply Yok, Süre Bitti ve Başvuruldu durumlarını Google Sheets'e işler.
    """
    print("\n" + "=" * 60)
    print("  LinkedIn Easy Apply Sınıflandırıcı (Başvuru Yapılmaz)")
    print("=" * 60)

    range_input = input(
        f"  Taranacak Skor Aralığı [Min-Maks, varsayılan {MIN_APPLICATION_SCORE}-{MAX_APPLICATION_SCORE}, tümü için 0-10]: "
    ).strip()
    min_score = MIN_APPLICATION_SCORE
    max_score = MAX_APPLICATION_SCORE
    if range_input:
        try:
            parts = [p.strip().replace(",", ".") for p in re.split(r"[-–\s]+", range_input) if p.strip()]
            if len(parts) == 1:
                min_score = float(parts[0])
            elif len(parts) >= 2:
                min_score = float(parts[0])
                max_score = float(parts[1])
        except ValueError:
            print(f"  [UYARI] Geçersiz giriş, varsayılan ({min_score}-{max_score}) kullanılıyor.")

    if min_score > max_score:
        min_score, max_score = max_score, min_score

    limit_input = input("  Maksimum taranacak ilan sayısı [varsayılan Tümü]: ").strip()
    max_items = None
    if limit_input:
        try:
            parsed = int(limit_input)
            if parsed > 0:
                max_items = parsed
        except ValueError:
            print("  [UYARI] Geçersiz sayı, tüm ilanlar taranacak.")

    eligible_jobs = get_eligible_jobs_for_application(min_score=min_score, max_score=max_score)
    linkedin_jobs = [j for j in eligible_jobs if is_linkedin_job_url(j.get("link", ""))]
    linkedin_jobs.sort(key=lambda x: x.get("score", 0), reverse=True)
    if max_items:
        linkedin_jobs = linkedin_jobs[:max_items]

    if not linkedin_jobs:
        print("\n  [BİLGİ] Sınıflandırılacak yeni LinkedIn ilanı bulunamadı.")
        return

    easy_client = LinkedInEasyApplyClient(cv_path=CV_PATH, allow_cv_upload=False)
    if not easy_client.has_valid_session():
        print("\n  [UYARI] LinkedIn session dosyası bulunamadı. Lütfen önce Menü 7'den oturum açın.")
        return

    ws = _get_sheet()
    if not ws:
        print("\n  [HATA] Google Sheets bağlantısı kurulamadı.")
        return

    print(f"\n  [BAŞLIYOR] {len(linkedin_jobs)} LinkedIn ilanı headless modda sınıflandırılacak (Ctrl+C ile durdurulabilir)...\n")
    progress = {"i": 0}
    total = len(linkedin_jobs)

    def on_result(job, info):
        progress["i"] += 1
        idx = progress["i"]
        status = info.get("status", "error")
        row_idx = job["row_idx"]
        title = job.get("title", "")[:55]
        score = job.get("score", 0)

        if status == "easy_apply":
            print(f"  [{idx}/{total}] [EASY APPLY VAR]   [{score:.1f}] {title} (Menü 8'e hazır)")
        elif status == "no_easy_apply":
            update_job_status(row_idx, "Easy Apply Yok", worksheet=ws)
            print(f"  [{idx}/{total}] [EASY APPLY YOK]   [{score:.1f}] {title}")
        elif status == "expired":
            update_job_status(row_idx, "Süre Bitti", worksheet=ws)
            print(f"  [{idx}/{total}] [SÜRE BİTTİ]       [{score:.1f}] {title}")
        elif status == "already_applied":
            update_job_status(row_idx, "Başvuruldu", worksheet=ws)
            print(f"  [{idx}/{total}] [BAŞVURULMUŞ]      [{score:.1f}] {title}")
        elif status == "unknown":
            print(f"  [{idx}/{total}] [BELİRSİZ/ATLANDI] [{score:.1f}] {title} -> {info.get('reason', '')[:80]}")
        elif status == "rate_limited":
            print(f"\n  [HIZ SINIRI / DURDURULDU] {info.get('reason')}")
        elif status == "session_expired":
            print(f"\n  [OTURUM BİTTİ] {info.get('reason')}")
        else:
            print(f"  [{idx}/{total}] [HATA]             [{score:.1f}] {title} -> {info.get('reason', '')[:80]}")

    summary = easy_client.classify_jobs(linkedin_jobs, on_result=on_result, headless=True)

    print("\n" + "=" * 60)
    print("  Sınıflandırma Tamamlandı!" + (" (Kullanıcı durdurdu)" if summary.get("interrupted") else (" (Hız sınırı koruması)" if summary.get("rate_limited") else "")))
    print(f"    Easy Apply Var   : {summary.get('easy_apply', 0)}")
    print(f"    Easy Apply Yok   : {summary.get('no_easy_apply', 0)}")
    print(f"    Süre Bitti       : {summary.get('expired', 0)}")
    print(f"    Zaten Başvurulmuş: {summary.get('already_applied', 0)}")
    print(f"    Belirsiz/Atlanan : {summary.get('unknown', 0)}")
    print(f"    Hata             : {summary.get('errors', 0)}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    menu_choice = show_menu()

    actions = {
        "1": lambda: run_pipeline(dry_run=False, clear=False),
        "2": lambda: run_pipeline(dry_run=False, clear=True),
        "3": lambda: run_pipeline(dry_run=False, sources={"linkedin", "kariyer", "rss"}),
        "4": lambda: run_pipeline(dry_run=False, sources={"jsearch"}),
        "5": lambda: run_pipeline(dry_run=True, clear=False),
        "6": lambda: (print("\n[INFO] Tablo düzeltiliyor...\n"), fix_sheet(), print("\n[BİTTİ] Tamamlandı!\n")),
        "7": run_linkedin_login,
        "8": run_autonomous_applications,
        "9": run_gmail_sync,
        "10": run_easy_apply_classifier,
        "11": lambda: print("\nÇıkış yapılıyor...\n")
    }

    if menu_choice in actions:
        actions[menu_choice]()
