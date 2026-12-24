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
