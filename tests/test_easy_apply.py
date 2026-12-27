import queue
import threading
import time
from pathlib import Path
from playwright.sync_api import sync_playwright
from src.clients.easy_apply_client import (
    LinkedInEasyApplyClient,
    _resume_name_matches,
    prompt_with_timeout,
)
from src.core.application_generator import ApplicationGenerator


def test_easy_apply_missing_session(tmp_path):
    fake_session = tmp_path / "non_existent_state.json"
    client = LinkedInEasyApplyClient(session_file=fake_session)

    assert client.has_valid_session() is False

    res = client.apply_to_job("https://www.linkedin.com/jobs/view/1234567890", dry_run=True)
    assert res["success"] is False
    assert "linkedin_state.json" in res["reason"]


def test_answer_form_question_chinese_language():
    gen = ApplicationGenerator()
    
    # 1. Çince dil yeterlilik dropdown sorusu
    opts = ["Select an option", "Native or bilingual", "Full professional", "Professional working", "Limited working", "Elementary", "None"]
    ans = gen.answer_form_question("What is your proficiency level in Chinese?", opts)
    assert ans == "None"

    # Türkçe seçenekli Çince sorusu
    opts_tr = ["Lütfen seçiniz", "Anadili", "İleri Seviye", "Orta Seviye", "Temel", "Yok"]
    ans_tr = gen.answer_form_question("Çince dil bilginiz nedir?", opts_tr)
    assert ans_tr == "Yok"

    # Çince deneyim yılı (Kullanıcı Kuralı: Asla 0 verilmez, deneyim yoksa 1)
    ans_years = gen.answer_form_question("How many years of work experience do you have with Chinese?")
    assert ans_years == "1"


def test_salary_expectation_questions():
    """Ücret / Maaş beklentisi soruları (45.000 TL / 1.200 USD aylık, 540.000 TL / 14.400 USD yıllık)."""
    gen = ApplicationGenerator()
    assert gen.answer_form_question("Ücret beklentiniz nedir?") == "45000"
    assert gen.answer_form_question("Maaş beklentiniz nedir?") == "45000"
    assert gen.answer_form_question("2027 yılı için ücret beklentinizi iletebilir misiniz?") == "45000"
    assert gen.answer_form_question("2027 YILI İÇİN ÜCRET BEKLENTİNİZİ İLETEBİLİR MİSİNİZ?") == "45000"
    assert gen.answer_form_question("Expected salary (monthly)") == "45000"
    assert gen.answer_form_question("Expected salary in USD") == "1200"
    assert gen.answer_form_question("Aylık dolar maaş beklentiniz") == "1200"
    assert gen.answer_form_question("Yıllık maaş beklentiniz nedir?") == "540000"
    assert gen.answer_form_question("Expected annual salary (USD)") == "14400"
    assert gen.answer_form_question("Hourly wage expectation") == "200"

    # Dropdown seçenekleri ile
    opts = ["Select an option", "20.000 TL - 30.000 TL", "40.000 TL - 50.000 TL", "55.000 TL+"]
    assert gen.answer_form_question("Ücret beklentisi aralığı", opts) == "40.000 TL - 50.000 TL"


def test_location_city_questions_return_ankara():
    """Location (city) alanları 'Ankara', evet/hayır ikamet soruları ise 'Evet'/'Yes' dönmeli."""
    gen = ApplicationGenerator()
    assert gen.answer_form_question("Location (city)*") == "Ankara"
    assert gen.answer_form_question("City") == "Ankara"
    assert gen.answer_form_question("Şehir / Konum") == "Ankara"
    assert gen.answer_form_question("Location (city)*", ["İstanbul", "Ankara", "İzmir"]) == "Ankara"
    assert gen.answer_form_question("Ankara'da ikamet ediyor musunuz?", ["Evet", "Hayır"]) == "Evet"
    assert gen.answer_form_question("Are you located in Ankara?", ["Yes", "No"]) == "Yes"


def test_user_specified_skills_years():
    """Kullanıcı Talebi: SQL: 3, .NET Core: 1, C#: 3, Asla 0 yıl tecrübe yok."""
    gen = ApplicationGenerator()
    assert gen.answer_form_question("SQL ile kaç yıllık iş deneyiminiz var?") == "3"
    assert gen.answer_form_question(".NET Core ile kaç yıllık iş deneyiminiz var?") == "1"
    assert gen.answer_form_question("C# ile kaç yıllık iş deneyiminiz var?") == "3"


def test_experience_years_rule_no_zero():
    """Kullanıcı Kuralı: 'Kaç yıl deneyiminiz var?' sorusuna asla '0' denmez. Varsa '3', Yoksa '1' denir."""
    gen = ApplicationGenerator()

    # 1. Deneyim olan alanlar -> "3"
    assert gen.answer_form_question("How many years of Unity experience do you have?") == "3"
    assert gen.answer_form_question("Kaç yıl C# tecrübeniz var?") == "3"
    assert gen.answer_form_question("Python deneyim yılı?") == "3"
    assert gen.answer_form_question("Kaç yıl yazılım geliştirme deneyiminiz var?") == "3"

    # 2. Deneyim olmayan alanlar -> "1" (asla "0" olmamalı)
    assert gen.answer_form_question("How many years of Java experience do you have?") == "1"
    assert gen.answer_form_question("Kaç yıl Flutter deneyiminiz var?") == "1"
    assert gen.answer_form_question("How many years of work experience do you have with Chinese?") == "1"
    assert gen.answer_form_question("Kaç yıl Ruby on Rails tecrübeniz var?") == "1"

    # 3. Seçenekli (dropdown) deneyim yılı sorularında eşleşme
    year_options = ["Select an option", "0", "1", "2", "3", "4+"]
    # Varsa -> "3"
    assert gen.answer_form_question("Years of experience with Unity", year_options) == "3"
    # Yoksa -> "1" (asla "0" seçilmez)
    assert gen.answer_form_question("Years of experience with Rust", year_options) == "1"


def test_answer_form_question_known_languages_and_skills():
    gen = ApplicationGenerator()

    # İngilizce
    opts_en = ["Select an option", "Native or bilingual", "Professional working", "Elementary", "None"]
    ans_en = gen.answer_form_question("English proficiency", opts_en)
    assert ans_en == "Professional working"

    # Unity / C# (Deneyim varsa 3)
    assert gen.answer_form_question("How many years of Unity experience do you have?") == "3"
    assert gen.answer_form_question("Kaç yıl C# tecrübeniz var?") == "3"

    # Vize sponsorluğu
    opts_spons = ["Yes", "No"]
    assert gen.answer_form_question("Will you now or in the future require visa sponsorship?", opts_spons) == "No"

    # Telefon Ülke Kodu (Asla Andorra (+376) seçmemeli, Turkey (+90) seçmeli)
    country_codes = [
        "Select an option",
        "Andorra (+376)",
        "United Arab Emirates (+971)",
        "Afghanistan (+93)",
        "Turkey (+90)",
        "United States (+1)"
    ]
    ans_code = gen.answer_form_question("Phone country code", country_codes)
    assert ans_code == "Turkey (+90)"
    assert ans_code != "Andorra (+376)"


def test_resume_name_matches_truncated_and_full():
    """LinkedIn'in kısaltılmış ve tam CV kart isimlerinin çapraz eşleşme olmadan doğruluğunu sınar."""
    pdfs = [
        Path("Taylan_Ozdemir_Automation_AI_CV.pdf"),
        Path("Taylan_Ozdemir_Game_Simulation_CV.pdf"),
        Path("Taylan_Ozdemir_IT_Systems_Automation_CV.pdf"),
        Path("Taylan_Ozdemir_Software_Systems_CV.pdf"),
    ]
    cards = [
        "Taylan_Ozdemir_Automation_AI_...",
        "Taylan_Ozdemir_Game_Simulatio...",
        "Taylan_Ozdemir_IT_Systems_Aut...",
        "Taylan_Ozdemir_Software_Syste...",
    ]

    for i, card_text in enumerate(cards):
        for j, pdf in enumerate(pdfs):
            expected = (i == j)
            assert _resume_name_matches(card_text, pdf) is expected, (
                f"Kart={card_text!r}, PDF={pdf.name!r} için {expected} beklendi"
            )

    # Tam dosya adı eşleşmesi
    for i, pdf in enumerate(pdfs):
        for j, other in enumerate(pdfs):
            assert _resume_name_matches(pdf.name, other) is (i == j)


def test_select_existing_resume_radio_cards_zero_upload(tmp_path):
    """Kayıtlı radio kartları arasından hedef CV seçilmeli, indirme ve dosya yükleme tetiklenmemeli."""
    dummy_pdf = tmp_path / "Taylan_Ozdemir_Software_Systems_CV.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf, allow_cv_upload=False)

    html = """
    <div role="dialog" id="dlg">
      <h2>Resume*</h2>
      <div class="jobs-document-upload-redesign-card__container">
        <label for="cv1">Taylan_Ozdemir_Automation_AI_...</label>
        <button type="button" aria-label="İndir" onclick="window.dlClicks = (window.dlClicks || 0) + 1">↓</button>
        <input type="radio" id="cv1" name="resume" checked />
      </div>
      <div class="jobs-document-upload-redesign-card__container">
        <label for="cv2">Taylan_Ozdemir_Game_Simulatio...</label>
        <button type="button" aria-label="Download" onclick="window.dlClicks = (window.dlClicks || 0) + 1">↓</button>
        <input type="radio" id="cv2" name="resume" />
      </div>
      <div class="jobs-document-upload-redesign-card__container">
        <label for="cv3">Taylan_Ozdemir_IT_Systems_Aut...</label>
        <button type="button" aria-label="Download" onclick="window.dlClicks = (window.dlClicks || 0) + 1">↓</button>
        <input type="radio" id="cv3" name="resume" />
      </div>
      <div class="jobs-document-upload-redesign-card__container">
        <label for="cv4">Taylan_Ozdemir_Software_Syste...</label>
        <button type="button" aria-label="İndir" onclick="window.dlClicks = (window.dlClicks || 0) + 1">↓</button>
        <input type="radio" id="cv4" name="resume" />
      </div>
      <input type="file" id="upload-cv" style="display:none" />
    </div>
    """

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html)
            dialog = page.locator("#dlg")

            client._fill_step_inputs(dialog, cv_path=dummy_pdf)

            assert page.locator("#cv4").is_checked() is True
            assert page.locator("#cv1").is_checked() is False
            assert page.evaluate("() => window.dlClicks || 0") == 0
            assert page.evaluate("() => document.getElementById('upload-cv').files.length") == 0
        finally:
            browser.close()


def test_select_existing_resume_role_radio_cards(tmp_path):
    """[role='radio'] kullanan CV kartlarında hedef kart seçilmeli, indirme ve upload çalışmamalı."""
    dummy_pdf = tmp_path / "Taylan_Ozdemir_Game_Simulation_CV.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf, allow_cv_upload=False)

    html = """
    <div role="dialog" id="dlg">
      <h2>Resume*</h2>
      <div class="jobs-document-upload-redesign-card__container" role="radio" id="rc1" aria-checked="true" onclick="selectCard('rc1')">
        <span>Taylan_Ozdemir_Automation_AI_...</span>
        <button type="button" aria-label="Download" onclick="event.stopPropagation(); window.dlClicks = (window.dlClicks || 0) + 1">↓</button>
      </div>
      <div class="jobs-document-upload-redesign-card__container" role="radio" id="rc2" aria-checked="false" onclick="selectCard('rc2')">
        <span>Taylan_Ozdemir_Game_Simulatio...</span>
        <button type="button" aria-label="İndir" onclick="event.stopPropagation(); window.dlClicks = (window.dlClicks || 0) + 1">↓</button>
      </div>
      <input type="file" id="upload-cv" style="display:none" />
    </div>
    <script>
      function selectCard(id) {
        document.querySelectorAll("[role='radio']").forEach(el => {
          el.setAttribute('aria-checked', el.id === id ? 'true' : 'false');
        });
      }
    </script>
    """

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html)
            dialog = page.locator("#dlg")

            client._fill_step_inputs(dialog, cv_path=dummy_pdf)

            assert page.locator("#rc2").get_attribute("aria-checked") == "true"
            assert page.locator("#rc1").get_attribute("aria-checked") == "false"
            assert page.evaluate("() => window.dlClicks || 0") == 0
            assert page.evaluate("() => document.getElementById('upload-cv').files.length") == 0
        finally:
            browser.close()


def test_answer_form_question_years_never_zero():
    """Ekran görüntüsündeki C/C++ soruları ve '0' seçeneği içeren dropdown asla '0' dönmemeli."""
    gen = ApplicationGenerator()
    assert gen.answer_form_question("C ile kaç yıllık iş deneyiminiz var?*") == "1"
    assert gen.answer_form_question("C++ ile kaç yıllık iş deneyiminiz var?*") == "3"
    assert gen.answer_form_question("C ile kaç yıllık iş deneyiminiz var?*", ["0", "5+"]) == "5+"


def test_never_zero_on_prefilled_linkedin_inputs_and_selects(tmp_path):
    """LinkedIn'in önceden '0' ile doldurduğu input, tipsiz input ve select alanları ezilerek >=1 yapılmalı."""
    dummy_pdf = tmp_path / "Taylan_Ozdemir_Software_Systems_CV.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)

    html = """
    <div role="dialog" id="dlg">
      <div class="fb-dash-form-element">
        <label for="cpp_in">C++ ile kaç yıllık iş deneyiminiz var?*</label>
        <input id="cpp_in" type="text" value="0" />
      </div>
      <div class="fb-dash-form-element">
        <label for="c_in">C ile kaç yıllık iş deneyiminiz var?*</label>
        <input id="c_in" type="text" value="0" />
      </div>
      <div class="fb-dash-form-element">
        <label for="go_in">Go ile kaç yıllık iş deneyiminiz var?*</label>
        <input id="go_in" value="0" />
      </div>
      <div class="fb-dash-form-element">
        <label for="rust_sel">Rust ile kaç yıllık iş deneyiminiz var?*</label>
        <select id="rust_sel">
          <option value="0" selected>0</option>
          <option value="1">1</option>
          <option value="2">2</option>
          <option value="3+">3+</option>
        </select>
      </div>
    </div>
    """

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html)
            dialog = page.locator("#dlg")

            client._fill_step_inputs(dialog)

            assert page.locator("#cpp_in").input_value() == "3"
            assert page.locator("#c_in").input_value() == "1"
            assert page.locator("#go_in").input_value() == "1"
            assert page.locator("#rust_sel").input_value() == "1"
        finally:
            browser.close()


def test_prompt_with_timeout_auto_approves():
    """Süre dolduğunda tepki yoksa otomatik olarak 'e' (onay) dönmeli."""
    q: "queue.Queue[str]" = queue.Queue()
    ans = prompt_with_timeout("Onay? ", timeout=0.15, default="e", _input_queue=q)
    assert ans == "e"


def test_prompt_with_timeout_user_input():
    """Kullanıcı süre dolmadan yanıt verirse kullanıcının yanıtı dönmeli."""
    q: "queue.Queue[str]" = queue.Queue()
    q.put("H\n")
    ans = prompt_with_timeout("Onay? ", timeout=1.0, default="e", _input_queue=q)
    assert ans == "h"


def test_prompt_with_timeout_pause_waits_indefinitely_for_explicit_decision():
    """'B' / 'bekle' girildiğinde geri sayım durmalı, boş ENTER yok sayılmalı ve E/H beklenmeli."""
    q: "queue.Queue[str]" = queue.Queue()
    q.put("b\n")

    def _delayed_reject():
        time.sleep(0.25)
        q.put("\n")  # 'B' sonrası alışkanlıkla basılan ENTER onaylamamalı
        time.sleep(0.05)
        q.put("h\n")

    t = threading.Thread(target=_delayed_reject, daemon=True)
    t.start()
    t0 = time.monotonic()
    ans = prompt_with_timeout("Onay? ", timeout=0.1, default="e", _input_queue=q)
    elapsed = time.monotonic() - t0
    t.join(timeout=1.0)
    assert ans == "h"
    assert elapsed >= 0.25

    q2: "queue.Queue[str]" = queue.Queue()
    q2.put("bekle\n")

    def _delayed_approve():
        time.sleep(0.25)
        q2.put("e\n")

    t2 = threading.Thread(target=_delayed_approve, daemon=True)
    t2.start()
    ans2 = prompt_with_timeout("Onay? ", timeout=0.1, default="h", _input_queue=q2)
    t2.join(timeout=1.0)
    assert ans2 == "e"


def test_prior_employment_relatives_legal_and_certification_questions():
    """Önceki çalışma, tanıdık, adli sicil -> No/Hayır; doğruluk beyanı -> YES/Evet."""
    gen = ApplicationGenerator()

    q_worked = "Have you worked for us before?*"
    assert gen.answer_form_question(q_worked) == "No"
    assert gen.answer_form_question(q_worked, ["Yes", "No"]) == "No"
    assert gen.answer_form_question(q_worked, ["Evet", "Hayır"]) == "Hayır"

    q_rapsodo = "Are you related to, or know anyone from Rapsodo?*"
    assert gen.answer_form_question(q_rapsodo) == "No"
    assert gen.answer_form_question(q_rapsodo, ["Yes, I know someone", "No"]) == "No"
    assert gen.answer_form_question(q_rapsodo, ["Evet", "Hayır"]) == "Hayır"

    # Şirket adındaki 'Games' teknik beceri kuralını tetiklememeli
    q_dream = "Are you related to, or know anyone from Dream Games?*"
    assert gen.answer_form_question(q_dream, ["Yes, I know someone", "No"]) == "No"

    q_convicted = "Have you been convicted by the courts of any criminal offence?*"
    assert gen.answer_form_question(q_convicted) == "No"
    assert gen.answer_form_question(q_convicted, ["Yes", "No"]) == "No"

    q_court = "Is there any relevant court action pending against you?*"
    assert gen.answer_form_question(q_court) == "No"
    assert gen.answer_form_question(q_court, ["Yes", "No"]) == "No"

    q_police = "Have you ever received a caution, reprimand or final warning from the police?*"
    assert gen.answer_form_question(q_police) == "No"
    assert gen.answer_form_question(q_police, ["Yes", "No"]) == "No"

    q_cert = (
        "I certify that the information contained in this application is correct to the best of my knowledge. "
        "I understand that to falsify information is grounds for refusing to hire me, or for discharge should I be hired.*"
    )
    assert gen.answer_form_question(q_cert) == "Yes"
    assert gen.answer_form_question(q_cert, ["YES", "NO"]) == "YES"


def test_detect_validation_errors(tmp_path):
    """Form doğrulama hatası (.artdeco-inline-feedback--error ve aria-invalid) tespit edilmeli."""
    dummy_pdf = tmp_path / "Taylan_Ozdemir_Software_Systems_CV.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)

    html_text_err = """
    <div role="dialog" id="dlg">
      <div class="fb-dash-form-element">
        <label for="pos">Hangi pozisyon için başvuru yaptınız? (1, 2, 3 ve 4)*</label>
        <input id="pos" type="text" value="Evet" aria-invalid="true" />
        <div class="artdeco-inline-feedback--error">Geçersiz giriş</div>
      </div>
    </div>
    """
    html_aria_only = """
    <div role="dialog" id="dlg">
      <input id="pos" type="text" value="Evet" aria-invalid="true" />
    </div>
    """

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html_text_err)
            assert client._detect_validation_errors(page.locator("#dlg")) == ["Geçersiz giriş"]

            page.set_content(html_aria_only)
            assert client._detect_validation_errors(page.locator("#dlg")) == ["Geçersiz giriş (aria-invalid)"]
        finally:
            browser.close()


def test_is_application_submitted_detection(tmp_path):
    """Başvuru tamamlanma ekranı/rozeti güvenli biçimde tespit edilmeli; yanlış pozitif üretmemeli."""
    dummy_pdf = tmp_path / "Taylan_Ozdemir_Software_Systems_CV.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)

    cases = [
        (
            '<div role="dialog" id="dlg"><p>Başvurunuz FEV Türkiye şirketine gönderildi</p><button>Bitti</button></div>',
            True,
        ),
        (
            '<div role="dialog" id="dlg"><p>Application sent</p><button>Done</button></div>',
            True,
        ),
        (
            '<div role="dialog" id="dlg"><p>Ek Sorular</p><button>İncele</button></div>',
            False,
        ),
        (
            '<div role="dialog" id="dlg" style="display:none"></div>'
            '<div class="artdeco-inline-feedback--success">Başvuruldu</div>',
            True,
        ),
        (
            '<div role="dialog" id="dlg" style="display:none"></div>'
            '<div><h1>Applied Machine Learning Engineer</h1><p>Work on applied AI.</p></div>',
            False,
        ),
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            for html_content, expected in cases:
                page.set_content(html_content)
                assert client._is_application_submitted(page, page.locator("#dlg")) is expected
        finally:
            browser.close()


def test_innova_hybrid_radio_with_overlay_does_not_hang(tmp_path):
    """Üzeri örtülü özel radio etiketleri Playwright'ı 30s+ dondurmamalı; maaş ve mobil yıl da dolmalı."""
    dummy_pdf = tmp_path / "Taylan_Ozdemir_Software_Systems_CV.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)

    html = """
    <div role="dialog" id="dlg">
      <div class="fb-dash-form-element" style="position:relative;">
        <fieldset>
          <legend>Haftada 3 gün ofis (24 saat) 2 gün evden çalışma modeline sıcak bakar mısınız?*</legend>
          <div style="position:relative;">
            <input type="radio" id="hyb_yes" name="hybrid" value="Yes" />
            <label for="hyb_yes">Yes</label>
            <div style="position:absolute; inset:0; z-index:99; background:transparent;"></div>
          </div>
          <div>
            <input type="radio" id="hyb_no" name="hybrid" value="No" />
            <label for="hyb_no">No</label>
          </div>
        </fieldset>
      </div>
      <div class="fb-dash-form-element">
        <label for="salary">Net ücret beklentiniz nedir?*</label>
        <input id="salary" type="text" value="" />
      </div>
      <div class="fb-dash-form-element">
        <label for="mobile_yrs">Mobil geliştirme alanında ( IOS ve Android) toplam kaç yıllık deneyiminiz bulunmaktadır?*</label>
        <input id="mobile_yrs" type="text" value="" />
      </div>
    </div>
    """

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html)
            dialog = page.locator("#dlg")

            t0 = time.monotonic()
            client._fill_step_inputs(dialog)
            elapsed = time.monotonic() - t0

            assert elapsed < 8.0, f"Form doldurma çok yavaş sürdü: {elapsed:.2f}s"
            assert page.locator("#hyb_yes").is_checked() is True
            assert page.locator("#salary").input_value() == "45000"
            assert page.locator("#mobile_yrs").input_value() == "1"
        finally:
            browser.close()


def test_salary_question_with_year_and_generic_aria_label(tmp_path):
    """Genel aria-label ('Tek satırlı metin') gerçek <label> okunmasını engellememeli."""
    dummy_pdf = tmp_path / "Taylan_Ozdemir_Software_Systems_CV.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)

    html = """
    <div role="dialog" id="dlg">
      <div class="fb-dash-form-element">
        <label for="sal2027">2027 yılı için ücret beklentinizi iletebilir misiniz?</label>
        <input id="sal2027" type="text" aria-label="Tek satırlı metin" value="" />
      </div>
    </div>
    """

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html)
            client._fill_step_inputs(page.locator("#dlg"))
            assert page.locator("#sal2027").input_value() == "45000"
        finally:
            browser.close()


def test_inspect_job_page_classifications(tmp_path):
    """_inspect_job_page ilanları başvuru yapmadan doğru sınıflandırmalı."""
    dummy_pdf = tmp_path / "Taylan_Ozdemir_Software_Systems_CV.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)

    cases = [
        ('<button>Kolay Başvuru</button>', "easy_apply", False),
        ('<a class="jobs-apply-button" href="#">Kolay Başvuru</a>', "easy_apply", False),
        ('<a href="https://careers.example.com">Başvur</a>', "no_easy_apply", True),
        ('<p>Bu iş ilanı artık başvuru kabul etmiyor.</p>', "expired", False),
        ('<div class="artdeco-inline-feedback--success">Başvuruldu</div>', "already_applied", False),
        ('<div><p>İçerik yükleniyor...</p></div>', "unknown", False),
        ('<div><p>Something went wrong</p></div>', "rate_limited", False),
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            for html_content, expected_status, expected_ext in cases:
                page.set_content(html_content)
                info = client._inspect_job_page(page)
                assert info["status"] == expected_status
                if expected_ext:
                    assert info.get("is_external") is True
        finally:
            browser.close()


def test_inspect_job_page_ignores_similar_jobs_cards(tmp_path):
    """Benzer iş ilanları kartlarındaki 'Kolay Başvuru' metni üst karttaki durumu ezmemeli."""
    dummy_pdf = tmp_path / "Taylan_Ozdemir_Software_Systems_CV.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)

    cases = [
        (
            '<div><div>Başvuru gönderildi</div></div>'
            '<div style="margin-top:900px;"><a href="/jobs/view/999">Senior Software Developer Company Kolay Başvuru</a></div>',
            "already_applied",
            False,
        ),
        (
            '<div><div>Artık başvuru kabul etmiyor</div><div>Başvuru gönderildi</div></div>',
            "already_applied",
            False,
        ),
        (
            '<div><a aria-label="Şirket web sitesinde başvur" href="https://www.linkedin.com/safety/go/?url=https://example.com">Başvur</a></div>'
            '<div style="margin-top:900px;"><a href="/jobs/view/888">Other Job Kolay Başvuru</a></div>',
            "no_easy_apply",
            True,
        ),
        (
            '<div><button aria-label="Bu işe kolay başvuru yapın">Kolay Başvuru</button></div>',
            "easy_apply",
            False,
        ),
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            for html_content, expected_status, expected_ext in cases:
                page.set_content(html_content)
                info = client._inspect_job_page(page)
                assert info["status"] == expected_status
                if expected_ext:
                    assert info.get("is_external") is True
        finally:
            browser.close()


def test_csharp_dotnet_years_returns_three():
    """'C#/.NET' sorusu 3, tek başına '.NET Core' sorusu 1 dönmeli."""
    gen = ApplicationGenerator()
    assert gen.answer_form_question("How many years of work experience do you have with C#/.NET?*") == "3"
    assert gen.answer_form_question("C# / .NET deneyiminiz kaç yıl?") == "3"
    assert gen.answer_form_question(".NET Core ile kaç yıllık iş deneyiminiz var?") == "1"


def test_radio_fires_real_click_and_resyncs_error_container(tmp_path):
    """Hata veren form bloğundaki işaretli radio butonlar gerçek click olayıyla yeniden senkronize edilmeli."""
    dummy_pdf = tmp_path / "Taylan_Ozdemir_Software_Systems_CV.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)

    html = """
    <div role="dialog" id="dlg">
      <div class="fb-dash-form-element" id="q1">
        <fieldset>
          <legend>Mobil müşteri edindirme konusunda deneyiminiz bulunuyor mu?*</legend>
          <input type="radio" id="q1_yes" name="q1" value="Yes" checked />
          <label for="q1_yes">Yes</label>
          <input type="radio" id="q1_no" name="q1" value="No" />
          <label for="q1_no">No</label>
        </fieldset>
        <div class="artdeco-inline-feedback--error" id="err1">Bu alanın doldurulması zorunludur</div>
      </div>
      <div class="fb-dash-form-element" id="q2">
        <fieldset>
          <legend>BFF katmanı ile yazılım gerçekleştirdiniz mi?*</legend>
          <input type="radio" id="q2_yes" name="q2" value="Yes" checked />
          <label for="q2_yes">Yes</label>
          <input type="radio" id="q2_no" name="q2" value="No" />
          <label for="q2_no">No</label>
        </fieldset>
        <div class="artdeco-inline-feedback--error" id="err2">Bu alanın doldurulması zorunludur</div>
      </div>
    </div>
    <script>
      window.clickCounts = { q1_yes: 0, q2_yes: 0 };
      ['q1_yes', 'q2_yes'].forEach(id => {
        const el = document.getElementById(id);
        const errId = id === 'q1_yes' ? 'err1' : 'err2';
        el.addEventListener('click', () => {
          window.clickCounts[id] += 1;
          const err = document.getElementById(errId);
          if (err) err.style.display = 'none';
        });
      });
    </script>
    """

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html)
            dialog = page.locator("#dlg")

            assert client._detect_validation_errors(dialog) == ["Bu alanın doldurulması zorunludur"]
            resynced = client._resync_error_radios_and_checkboxes(dialog)
            assert resynced is True
            assert page.locator("#q1_yes").is_checked() is True
            assert page.locator("#q2_yes").is_checked() is True
            assert page.evaluate("() => window.clickCounts.q1_yes") >= 1
            assert page.evaluate("() => window.clickCounts.q2_yes") >= 1
            assert client._detect_validation_errors(dialog) == []
        finally:
            browser.close()


def test_salary_in_turkish_liras_not_treated_as_language():
    gen = ApplicationGenerator()
    gen.client = None
    expected_salary = str(gen.profile.get("common_answers", {}).get("salary_expectation", "45000"))

    ans = gen.answer_form_question(
        "To not waste your time, can you please share your monthly salary expectation in Turkish Liras?*"
    )
    assert ans == expected_salary
    assert ans != "Anadili (Native)"

    lang_ans = gen.answer_form_question("What is your Turkish proficiency level?")
    assert lang_ans == "Anadili (Native)"


def test_turkish_academic_and_defense_screening_questions():
    gen = ApplicationGenerator()
    gen.client = None
    ans_cfg = gen.profile.get("common_answers", {})

    assert gen.answer_form_question(
        'Lisans eğitiminize yerleştiğiniz ÖSYM sıralamanızı belirtiniz. (Dikey Geçiş Sınavı ile mezun olduğunuz lisans bölümünüze yerleştiyseniz "0" yazınız.)'
    ) == str(ans_cfg.get("osym_ranking", "143000"))

    assert gen.answer_form_question(
        'Lisans not ortalamanızı belirtiniz. (Ortalamanızı 4\'lük sisteme göre belirtmeniz gerekmektedir. Ondalık bilgi için "." kullanınız.)*'
    ) == str(ans_cfg.get("gpa", "3.09"))

    tubitak_q = "Lisans eğitimi gördüğünüz alanda, TÜBİTAK, Sanayi ve Teknoloji Bakanlığı veya Avrupa Birliği'nin ulusal/uluslararası projelerinden herhangi birinde araştırmacı veya bursiyer olarak görev aldınız mı?*"
    assert gen.answer_form_question(tubitak_q) == "Hayır"
    assert gen.answer_form_question(tubitak_q, options=["Evet", "Hayır"]) == "Hayır"

    ales_q = "Sonucu son 5 yıla ait olmak üzere branşınız ile ilgili alanda 90 ve üzeri ALES (Akademik Personel ve Lisansüstü Eğitimi Giriş Sınavı) sonucunuz bulunuyor mu?*"
    assert gen.answer_form_question(ales_q) == "Hayır"
    assert gen.answer_form_question(ales_q, options=["Yes", "No"]) == "No"

    # 'sales' must NOT trigger the ALES rule
    assert gen.answer_form_question("Do you have 2 years of B2B sales experience?", options=["Yes", "No"]) != "ALES"
    assert gen.is_years_question("Mezuniyetiniz sonrası toplam deneyiminizi belirtiniz.") is True
    assert gen.answer_form_question("Mezuniyetiniz sonrası toplam deneyiminizi belirtiniz.") == str(ans_cfg.get("post_graduation_experience", "3"))

    driver_q = "Geçerli bir sürücü belgeniz var mı?"
    assert gen.answer_form_question(driver_q) == "Evet"
    assert gen.answer_form_question(driver_q, options=["Evet", "Hayır"]) == "Evet"
    assert gen.answer_form_question(driver_q, options=["Yes", "No"]) == "Yes"


def test_inspect_job_page_detects_su_an_basvuru_kabul_etmiyor_as_expired(tmp_path):
    dummy_pdf = tmp_path / "cv.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)
    html = """
    <html><body>
      <div>
        <h1>Data Engineer</h1>
        <p>Verinin Mutfağı</p>
        <span>Şu an başvuru kabul etmiyor</span>
      </div>
    </body></html>
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html)
            res = client._inspect_job_page(page)
            assert res["status"] == "expired"
        finally:
            browser.close()


def test_inspect_job_page_waits_for_async_kolay_basvuru_button(tmp_path):
    dummy_pdf = tmp_path / "cv.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)
    html = """
    <html><body>
      <div id="root">Loading...</div>
      <script>
        setTimeout(() => {
          document.getElementById('root').innerHTML =
            '<a href="https://www.linkedin.com/" aria-label="Bu işe kolay başvuru yapın">Kolay Başvuru</a>';
        }, 900);
      </script>
    </body></html>
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html)
            res = client._inspect_job_page(page)
            assert res["status"] == "easy_apply"
        finally:
            browser.close()


def test_inspect_job_page_accepts_same_job_href_and_rejects_similar_job_href(tmp_path):
    dummy_pdf = tmp_path / "cv.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4 dummy")
    client = LinkedInEasyApplyClient(session_file=tmp_path / "state.json", cv_path=dummy_pdf)
    job_url = "https://www.linkedin.com/jobs/view/engineering-manager-at-ap-cb-4502355345/"

    html_both = f"""
    <html><body>
      <div>
        <a href="https://www.linkedin.com/jobs/view/9999999999/">Kolay Başvuru</a>
        <a href="{job_url}" aria-label="Bu işe kolay başvuru yapın">Kolay Başvuru</a>
      </div>
    </body></html>
    """
    html_only_similar = """
    <html><body>
      <div>
        <a href="https://www.linkedin.com/jobs/view/9999999999/">Kolay Başvuru</a>
      </div>
    </body></html>
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.route(job_url, lambda route: route.fulfill(status=200, content_type="text/html", body=html_both))
            page.goto(job_url)
            res = client._inspect_job_page(page)
            assert res["status"] == "easy_apply"
            assert "4502355345" in (res["button"].get_attribute("href") or "")

            page.unroute(job_url)
            page.route(job_url, lambda route: route.fulfill(status=200, content_type="text/html", body=html_only_similar))
            page.goto(job_url)
            res_sim = client._inspect_job_page(page)
            assert res_sim["status"] != "easy_apply"
        finally:
            browser.close()

