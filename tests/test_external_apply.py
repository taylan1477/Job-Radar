from pathlib import Path

from playwright.sync_api import sync_playwright

from src.clients.external_apply_client import (
    ExternalApplyClient,
    detect_ats_platform,
    is_valid_http_url,
)
from src.core.application_generator import ApplicationGenerator


def _make_client(tmp_path):
    profile_path = Path("cv_profile.example.yaml")
    gen = ApplicationGenerator(profile_path=profile_path)
    gen.client = None
    cv_file = tmp_path / "Alex_Doe_CV.pdf"
    cv_file.write_bytes(b"%PDF-1.4 fake cv")
    return ExternalApplyClient(cv_path=cv_file, generator=gen), cv_file


def test_is_valid_http_url_and_ats_detection():
    assert is_valid_http_url("https://jobs.lever.co/picus/123") is True
    assert is_valid_http_url("http://example.com/apply") is True
    assert is_valid_http_url("javascript:alert(1)") is False
    assert is_valid_http_url("file:///etc/passwd") is False
    assert is_valid_http_url("data:text/html,hi") is False
    assert is_valid_http_url("") is False

    assert detect_ats_platform("https://jobs.lever.co/picus/abc") == "lever"
    assert detect_ats_platform("https://boards.greenhouse.io/acme/jobs/1") == "greenhouse"
    assert detect_ats_platform("https://jobs.ashbyhq.com/acme/123") == "ashby"
    assert detect_ats_platform("https://apply.workable.com/acme/j/123") == "workable"
    assert detect_ats_platform("https://acme.wd3.myworkdayjobs.com/en-US/Careers/job/1") == "workday"
    assert detect_ats_platform("https://careers.example.com/apply") == "generic"
    # URL domain must win over misleading words inside HTML (e.g. 'clever' contains 'lever')
    assert (
        detect_ats_platform(
            "https://fugo-games.breezy.hr/p/e85cc5876bd5-product-specialist?utm_source=gamecompanies.com",
            '<form class="application-form">clever</form>',
        )
        == "breezy"
    )


def test_lever_form_autofill_and_optional_field_skip(tmp_path):
    client, cv_file = _make_client(tmp_path)
    lever_html = """
    <html><body>
      <h2>SUBMIT YOUR APPLICATION</h2>
      <form class="application-form">
        <div class="application-question">
          <div class="application-label">Resume/CV *</div>
          <input type="file" name="resume" />
        </div>
        <div class="application-question">
          <div class="application-label">Full name *</div>
          <input type="text" name="name" required />
        </div>
        <div class="application-question">
          <div class="application-label">Email *</div>
          <input type="email" name="email" required />
        </div>
        <div class="application-question">
          <div class="application-label">Phone *</div>
          <input type="tel" name="phone" required />
        </div>
        <div class="application-question">
          <div class="application-label">Current location</div>
          <input type="text" name="location" />
        </div>
        <div class="application-question">
          <div class="application-label">Current company</div>
          <input type="text" name="org" value="OldParsedCompany" />
        </div>
        <h3>LINKS</h3>
        <div class="application-question">
          <div class="application-label">LinkedIn URL</div>
          <input type="text" name="urls[LinkedIn]" />
        </div>
        <div class="application-question">
          <div class="application-label">Twitter URL</div>
          <input type="text" name="urls[Twitter]" />
        </div>
        <div class="application-question">
          <div class="application-label">GitHub URL</div>
          <input type="text" name="urls[GitHub]" />
        </div>
        <div class="application-question">
          <div class="application-label">Portfolio URL</div>
          <input type="text" name="urls[Portfolio]" />
        </div>
        <div class="application-question">
          <div class="application-label">Other website</div>
          <input type="text" name="urls[Other]" />
        </div>
        <button type="submit" data-qa="btn-submit">SUBMIT APPLICATION</button>
      </form>
    </body></html>
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(lever_html)

        summary = client._fill_external_form(page, cv_file, "lever", {"title": "Software Engineer", "company": "Picus"})
        assert summary["cv_uploaded"] is True
        assert page.locator('input[name="name"]').input_value() == "Alex Doe"
        assert page.locator('input[name="email"]').input_value() == "alex.doe@example.com"
        assert page.locator('input[name="phone"]').input_value() == "+90 555 000 0000"
        assert page.locator('input[name="location"]').input_value() == "Ankara, Turkey"
        assert page.locator('input[name="org"]').input_value() == ""
        assert page.locator('input[name="urls[LinkedIn]"]').input_value() == "https://linkedin.com/in/alexdoe"
        assert page.locator('input[name="urls[GitHub]"]').input_value() == "https://github.com/alexdoe"
        assert page.locator('input[name="urls[Portfolio]"]').input_value() == "https://github.com/alexdoe/portfolio"
        # Optional absent fields must stay cleanly empty
        assert page.locator('input[name="urls[Twitter]"]').input_value() == ""
        assert page.locator('input[name="urls[Other]"]').input_value() == ""
        assert client._find_submit_button(page) is not None
        browser.close()


def test_greenhouse_first_last_name_and_required_checkbox(tmp_path):
    client, cv_file = _make_client(tmp_path)
    gh_html = """
    <html><body>
      <form id="application_form">
        <div class="field">
          <label for="first_name">First Name *</label>
          <input id="first_name" type="text" required />
        </div>
        <div class="field">
          <label for="last_name">Last Name *</label>
          <input id="last_name" type="text" required />
        </div>
        <div class="field">
          <label for="gdpr">I agree to the GDPR privacy policy *</label>
          <input id="gdpr" type="checkbox" required />
        </div>
        <div class="field">
          <label for="news">Subscribe to marketing newsletter</label>
          <input id="news" type="checkbox" />
        </div>
      </form>
    </body></html>
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(gh_html)

        client._fill_external_form(page, cv_file, "greenhouse", {})
        assert page.locator("#first_name").input_value() == "Alex"
        assert page.locator("#last_name").input_value() == "Doe"
        assert page.locator("#gdpr").is_checked() is True
        assert page.locator("#news").is_checked() is False
        browser.close()


def test_captcha_and_login_wall_detected_never_bypassed(tmp_path):
    client, _ = _make_client(tmp_path)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        page.set_content('<html><body><div class="cf-turnstile" data-sitekey="abc">Verify you are human</div></body></html>')
        res_cap = client._detect_blockers(page)
        assert res_cap["captcha"] is True
        assert res_cap["login_wall"] is False

        page.set_content('<html><body><h2>Sign in to apply</h2><input type="email" /><input type="password" /></body></html>')
        res_login = client._detect_blockers(page)
        assert res_login["login_wall"] is True
        assert res_login["captcha"] is False

        page.set_content('<html><body><div>There was an error verifying your application. Please try again.</div></body></html>')
        res_lever_err = client._detect_blockers(page)
        assert res_lever_err["captcha"] is True
        assert "hCaptcha" in res_lever_err["reason"]

        browser.close()


def test_breezy_multihop_apply_to_position_cover_letter_and_radio(tmp_path):
    client, cv_file = _make_client(tmp_path)
    captured = {}

    def _fake_cover_letter(job_title, company, job_description="", language="en"):
        captured["title"] = job_title
        captured["company"] = company
        captured["job_description"] = job_description
        captured["language"] = language
        return "Hello Fugo Games team, I am excited to apply for Product Specialist."

    client.generator.generate_cover_letter = _fake_cover_letter

    agg_url = "https://gamecompanies.com/jobs/product-specialist-1"
    breezy_url = "https://fugo-games.breezy.hr/p/e85cc5876bd5-product-specialist"
    breezy_apply_url = "https://fugo-games.breezy.hr/p/e85cc5876bd5/apply"

    pages = {
        agg_url: f"""
        <html><body>
          <main>
            <h1>Product Specialist</h1>
            <p>Short aggregator summary about mobile gaming opportunities in Istanbul for talented designers.</p>
            <a href="{breezy_url}">Apply</a>
          </main>
        </body></html>
        """,
        breezy_url: f"""
        <html><body>
          <div class="description">
            <h1>Product Specialist at Fugo Games</h1>
            <p>Design and create engaging well-balanced mobile game levels, playtest mechanics, refine game feel and analyze player behavior with the product team.</p>
            <a href="#">Apply Using LinkedIn</a>
            <a href="{breezy_apply_url}">Apply To Position</a>
          </div>
        </body></html>
        """,
        breezy_apply_url: """
        <html><body>
          <form>
            <div class="section">
              <label for="resume">Upload Resume*</label>
              <input id="resume" type="file" name="resume" />
            </div>
            <div class="section">
              <label for="full_name">Full Name *</label>
              <input id="full_name" type="text" />
            </div>
            <div class="section">
              <label for="email">Email Address *</label>
              <input id="email" type="email" />
            </div>
            <div class="section">
              <label for="phone">Phone Number *</label>
              <input id="phone" type="tel" />
            </div>
            <div class="section">
              <h3>Cover Letter (Optional)</h3>
              <textarea name="cover_letter"></textarea>
            </div>
            <div class="question">
              <p>Do you consent to the evaluation of your application for affiliated companies of Fugo Games? *</p>
              <label><input type="radio" name="consent_affiliated" value="yes" /> Yes</label>
              <label><input type="radio" name="consent_affiliated" value="no" /> No</label>
            </div>
            <button type="submit">Submit Application</button>
          </form>
        </body></html>
        """,
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()

        def _handle(route):
            body = pages.get(route.request.url)
            if body is not None:
                route.fulfill(status=200, content_type="text/html", body=body)
            else:
                route.abort()

        context.route("**/*", _handle)
        page.goto(agg_url, wait_until="domcontentloaded")

        target_page, job_desc = client._navigate_to_form_if_needed(context, page)
        assert target_page.url == breezy_apply_url
        assert "well-balanced mobile game levels" in job_desc

        summary = client._fill_external_form(
            target_page,
            cv_file,
            detect_ats_platform(target_page.url),
            {"title": "Product Specialist", "company": "Fugo Games"},
            job_description=job_desc,
        )

        assert summary["cv_uploaded"] is True
        assert target_page.locator("#full_name").input_value() == "Alex Doe"
        assert target_page.locator("#email").input_value() == "alex.doe@example.com"
        assert target_page.locator("#phone").input_value() == "+90 555 000 0000"
        assert captured["company"] == "Fugo Games"
        assert captured["language"] == "en"
        assert "well-balanced mobile game levels" in captured["job_description"]
        assert "excited to apply" in target_page.locator('textarea[name="cover_letter"]').input_value()
        assert target_page.locator('input[name="consent_affiliated"][value="yes"]').is_checked() is True
        assert client._find_submit_button(target_page) is not None

        browser.close()


def test_lever_async_resume_parser_current_company_cleared(tmp_path):
    client, cv_file = _make_client(tmp_path)
    lever_async_html = """
    <html><body>
      <form class="application-form">
        <div class="application-question">
          <div class="application-label">Resume/CV *</div>
          <input id="resume" type="file" name="resume" />
          <div class="resume-upload-working" style="display:none">Analyzing...</div>
          <div class="resume-upload-success" style="display:none">Success!</div>
        </div>
        <div class="application-question">
          <div class="application-label">Current company</div>
          <input type="text" name="org" value="" />
        </div>
      </form>
      <script>
        document.getElementById('resume').addEventListener('change', () => {
          document.querySelector('.resume-upload-working').style.display = 'block';
          setTimeout(() => {
            document.querySelector('input[name="org"]').value = 'SoloRota';
            document.querySelector('.resume-upload-working').style.display = 'none';
            document.querySelector('.resume-upload-success').style.display = 'block';
          }, 600);
        });
      </script>
    </body></html>
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(lever_async_html)

        summary = client._fill_external_form(page, cv_file, "lever", {})
        assert summary["cv_uploaded"] is True
        assert page.locator('input[name="org"]').input_value() == ""
        browser.close()


def test_detect_cover_letter_language():
    from src.clients.external_apply_client import detect_cover_letter_language

    assert (
        detect_cover_letter_language(
            "Yazılım Mühendisi",
            "Aranan nitelikler: Python ve SQL deneyimi. İş tanımı kapsamında geliştirme yapılacaktır.",
        )
        == "tr"
    )
    assert (
        detect_cover_letter_language(
            "Software Engineer",
            "We are looking for a backend engineer experienced with Python, Docker, and REST APIs.",
        )
        == "en"
    )


def test_external_form_uploads_cv_and_cover_letter_pdf_and_reuses_text(tmp_path):
    client, cv_file = _make_client(tmp_path)
    cl_pdf = tmp_path / "Alex_Doe_CoverLetter_Acme_Dev.pdf"
    cl_pdf.write_bytes(b"%PDF-1.4 cover letter")

    cl_calls = []
    client.generator.generate_cover_letter = lambda *a, **kw: cl_calls.append(1) or "Should not be called"

    html = """
    <html><body>
      <form>
        <div class="section">
          <label for="resume">Resume / CV *</label>
          <input id="resume" type="file" name="resume" />
        </div>
        <div class="section">
          <label for="cover_file">Cover Letter (PDF)</label>
          <input id="cover_file" type="file" name="cover_letter_file" />
        </div>
        <div class="section">
          <label for="cover_text">Cover Letter</label>
          <textarea id="cover_text" name="cover_letter"></textarea>
        </div>
      </form>
    </body></html>
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html)

        summary = client._fill_external_form(
            page,
            cv_file,
            "generic",
            {"title": "Dev", "company": "Acme"},
            cover_letter_pdf=cl_pdf,
            cover_letter_text="Pre-generated letter content.",
        )
        assert summary["cv_uploaded"] is True
        assert summary["cover_letter_uploaded"] is True
        assert page.locator("#cover_text").input_value() == "Pre-generated letter content."
        assert cl_calls == []
        browser.close()
