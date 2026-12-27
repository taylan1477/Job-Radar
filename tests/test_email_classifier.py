from src.core.email_classifier import EmailClassifier


def test_classify_rejection_english():
    classifier = EmailClassifier()
    email_data = {
        "from": "Acme Talent Team <jobs@acme.com>",
        "subject": "Update on your application at Acme",
        "body": "Thank you for applying. Unfortunately, after careful consideration, we have decided to pursue other candidates who more closely align with our needs."
    }
    result = classifier.classify_email(email_data)
    assert result["status"] == "Reddedildi"
    assert result["confidence"] >= 0.9


def test_classify_rejection_turkish():
    classifier = EmailClassifier()
    email_data = {
        "from": "İK Departmanı <ik@sirket.com.tr>",
        "subject": "Başvurunuz Hakkında Bilgilendirme",
        "body": "Değerli Adayımız, başvurunuz incelenmiş olup bu pozisyon için başka adaylarla devam etme kararı aldığımızı üzülerek bildiririz."
    }
    result = classifier.classify_email(email_data)
    assert result["status"] == "Reddedildi"


def test_classify_interview_english():
    classifier = EmailClassifier()
    email_data = {
        "from": "Recruiter <recruiting@gamecorp.io>",
        "subject": "Invitation to Interview: Game Developer",
        "body": "We were very impressed with your background! We would like to schedule an interview with our engineering lead next week."
    }
    result = classifier.classify_email(email_data)
    assert result["status"] == "Mülakat"
    assert result["confidence"] >= 0.9


def test_classify_interview_turkish():
    classifier = EmailClassifier()
    email_data = {
        "from": "İnsan Kaynakları <ik@teknoloji.com.tr>",
        "subject": "Teknik Mülakat Daveti",
        "body": "Merhaba, başvurunuz olumlu değerlendirilmiştir. Bir sonraki aşama olarak online teknik mülakat planlamak istiyoruz."
    }
    result = classifier.classify_email(email_data)
    assert result["status"] == "Mülakat"


def test_classify_irrelevant():
    classifier = EmailClassifier()
    email_data = {
        "from": "Bülten Servisi <newsletter@weeklydev.io>",
        "subject": "This Week in Tech: New Python 3.14 Features",
        "body": "Discover the latest changes in Python, AI frameworks, and game development news."
    }
    result = classifier.classify_email(email_data)
    assert result["status"] == "İlgisiz"


def test_classify_linkedin_receipt_fast_path_skips_llm():
    classifier = EmailClassifier()
    llm_called = []
    classifier._classify_with_llm = lambda *args, **kwargs: llm_called.append(True)

    receipt = classifier.classify_email({
        "from": "LinkedIn <jobs-noreply@linkedin.com>",
        "subject": "Taylan Özgür, başvurunuz Acme şirketine gönderildi",
        "body": "Başvurunuz başarıyla iletildi."
    })
    assert receipt["status"] == "Başvuruldu"
    assert llm_called == []

    viewed = classifier.classify_email({
        "from": "LinkedIn <jobs-noreply@linkedin.com>",
        "subject": "Başvurunuz Acme tarafından görüntülendi",
        "body": ""
    })
    assert viewed["status"] == "Başvuruldu"
    assert llm_called == []


def test_gmail_sync_matches_turkish_company_and_prefers_title(monkeypatch):
    import main

    class _FakeTracker:
        def is_configured(self):
            return True

        def fetch_recent_emails(self, days=30, limit=500):
            assert limit >= 500
            return [{
                "from": "LinkedIn <jobs-noreply@linkedin.com>",
                "subject": "İnnova Bilişim şirketindeki Mobil Yazılım Geliştirme Müdürü başvurunuz",
                "body": "Maalesef başka adaylarla devam etme kararı aldık.",
            }]

    class _FakeClassifier:
        def classify_email(self, em):
            return {
                "status": "Reddedildi",
                "confidence": 0.95,
                "reason": "Red kalıbı",
                "extracted_company": "İnnova Bilişim",
            }

    updates = []
    monkeypatch.setattr(main, "GmailTracker", _FakeTracker)
    monkeypatch.setattr(main, "EmailClassifier", _FakeClassifier)
    monkeypatch.setattr(
        main,
        "get_applied_jobs",
        lambda: [
            {"row_idx": 10, "title": "Backend Engineer", "company": "Innova", "status": "Başvuruldu"},
            {"row_idx": 38, "title": "Mobil Yazılım Geliştirme Müdürü / Ankara", "company": "Innova", "status": "Başvuruldu"},
        ],
    )
    monkeypatch.setattr(main, "update_job_status", lambda row_idx, status: updates.append((row_idx, status)) or True)

    main.run_gmail_sync()
    assert updates == [(38, "Reddedildi")]


def test_application_rejected_and_assessment_false_positive():
    classifier = EmailClassifier()
    llm_called = []
    classifier._classify_with_llm = lambda *args, **kwargs: llm_called.append(True)

    li_rej = classifier.classify_email({
        "from": "LinkedIn <jobs-noreply@linkedin.com>",
        "subject": "Mirsis şirketindeki Java Software Engineer başvurunuz",
        "body": "Detaylar: https://www.linkedin.com/comm/jobs/view/123?trk=application_rejected",
    })
    assert li_rej["status"] == "Reddedildi"
    assert llm_called == []

    careful = classifier.classify_email({
        "from": "Careers <careers@sezzle.com>",
        "subject": "Update on your application",
        "body": "After careful assessment of your application, we decided not to proceed at this time.",
    })
    assert careful["status"] == "Reddedildi"
    assert careful["status"] != "Mülakat"


def test_llm_429_stops_further_calls_without_spam():
    from types import SimpleNamespace

    calls = []

    def _raise_429(**kwargs):
        calls.append(1)
        raise RuntimeError("429 RESOURCE_EXHAUSTED quota exceeded")

    fake_gen = SimpleNamespace(client=SimpleNamespace(models=SimpleNamespace(generate_content=_raise_429)))
    classifier = EmailClassifier(generator=fake_gen)

    assert classifier._classify_with_llm("hr@a.com", "Update 1", "Body 1") is None
    assert classifier._classify_with_llm("hr@b.com", "Update 2", "Body 2") is None
    assert len(calls) == 1
    assert classifier.rate_limited_count == 2


def test_gmail_sync_astor_token_match_interview_mapping_and_clean_summary(monkeypatch, capsys):
    import main

    class _FakeTracker:
        def is_configured(self):
            return True

        def fetch_recent_emails(self, days=30, limit=500):
            return [
                {
                    "from": "LinkedIn <jobs-noreply@linkedin.com>",
                    "subject": "Astor Enerji şirketindeki Otomasyon Bakım Onarım Mühendisi başvurunuz",
                    "body": "https://www.linkedin.com/jobs/view/1?trk=application_rejected",
                },
                {
                    "from": "Recruiting <jobs@acme.io>",
                    "subject": "Technical interview invitation",
                    "body": "We would love to schedule an interview for Software Engineer.",
                },
                {
                    "from": "HR <hr@failco.com>",
                    "subject": "Application update",
                    "body": "Unfortunately we decided not to proceed.",
                },
            ]

    class _FakeClassifier:
        rate_limited_count = 2
        llm_error_count = 0

        def classify_email(self, em):
            subj = em["subject"]
            if "Astor" in subj:
                return {"status": "Reddedildi", "extracted_company": "Astor Enerji"}
            if "Technical interview" in subj:
                return {"status": "Mülakat", "extracted_company": "Acme"}
            return {"status": "Reddedildi", "extracted_company": "FailCo"}

    updates = []

    def _fake_update(row_idx, status):
        updates.append((row_idx, status))
        return row_idx != 99

    monkeypatch.setattr(main, "GmailTracker", _FakeTracker)
    monkeypatch.setattr(main, "EmailClassifier", _FakeClassifier)
    monkeypatch.setattr(
        main,
        "get_applied_jobs",
        lambda: [
            {"row_idx": 114, "title": "Otomasyon Bakım Onarım Mühendisi", "company": "ASTOR A.Ş.", "status": "Başvuruldu"},
            {"row_idx": 50, "title": "Software Engineer", "company": "Acme Corp", "status": "Başvuruldu"},
            {"row_idx": 99, "title": "Dev", "company": "FailCo", "status": "Başvuruldu"},
        ],
    )
    monkeypatch.setattr(main, "update_job_status", _fake_update)

    main.run_gmail_sync()
    out = capsys.readouterr().out
    assert (114, "Reddedildi") in updates
    assert (50, "Favori") in updates
    assert "★ Mülakat / Değerlendirme (1):" in out
    assert "✓ Güncellenenler (1):" in out
    assert "✗ Güncellenemeyenler (1):" in out
    assert "429" in out
    assert "Özet: 2 güncellendi | 1 mülakat | 0 zaten güncel | 0 eşleşmedi" in out
