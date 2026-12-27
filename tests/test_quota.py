from datetime import datetime, timedelta, timezone
from pathlib import Path

import main
from src.clients.gmail_tracker import _is_linkedin_application_confirmation
from src.utils.quota import (
    get_daily_easy_apply_status,
    get_reset_window,
    record_easy_apply,
)

TZ_TR = timezone(timedelta(hours=3))


class _FakeGmailTracker:
    def __init__(self, count, configured=True):
        self._count = count
        self._configured = configured

    def is_configured(self):
        return self._configured

    def count_linkedin_easy_applies_since(self, since_dt):
        return self._count


def test_reset_window_before_and_after_11am():
    ws1, nr1 = get_reset_window(datetime(2026, 12, 21, 22, 0, tzinfo=TZ_TR), reset_hour=11)
    assert ws1 == datetime(2026, 12, 21, 11, 0, tzinfo=TZ_TR)
    assert nr1 == datetime(2026, 12, 22, 11, 0, tzinfo=TZ_TR)

    ws2, nr2 = get_reset_window(datetime(2026, 12, 22, 10, 59, tzinfo=TZ_TR), reset_hour=11)
    assert ws2 == datetime(2026, 12, 21, 11, 0, tzinfo=TZ_TR)
    assert nr2 == datetime(2026, 12, 22, 11, 0, tzinfo=TZ_TR)

    ws3, nr3 = get_reset_window(datetime(2026, 12, 22, 11, 0, tzinfo=TZ_TR), reset_hour=11)
    assert ws3 == datetime(2026, 12, 22, 11, 0, tzinfo=TZ_TR)
    assert nr3 == datetime(2026, 12, 23, 11, 0, tzinfo=TZ_TR)


def test_record_and_floor_survives_gmail_lag_and_resets_next_day(tmp_path):
    history_file = tmp_path / "easy_apply_history.json"
    now_day1 = datetime(2026, 12, 21, 22, 10, tzinfo=TZ_TR)

    record_easy_apply(now=now_day1, reset_hour=11, history_path=history_file, min_window_count=35)
    status = get_daily_easy_apply_status(
        limit=35,
        reset_hour=11,
        history_path=history_file,
        gmail_tracker=_FakeGmailTracker(34),
        now=now_day1,
    )
    assert status["used"] == 35
    assert status["remaining"] == 0
    assert status["source"] == "gmail+local"

    now_day2 = datetime(2026, 12, 22, 11, 1, tzinfo=TZ_TR)
    status_next = get_daily_easy_apply_status(
        limit=35,
        reset_hour=11,
        history_path=history_file,
        gmail_tracker=_FakeGmailTracker(0),
        now=now_day2,
    )
    assert status_next["used"] == 0
    assert status_next["remaining"] == 35


def test_gmail_offline_fallback_uses_local_count(tmp_path):
    history_file = tmp_path / "easy_apply_history.json"
    now = datetime(2026, 12, 21, 15, 0, tzinfo=TZ_TR)
    record_easy_apply(now=now, reset_hour=11, history_path=history_file)
    record_easy_apply(now=now + timedelta(minutes=1), reset_hour=11, history_path=history_file)

    status = get_daily_easy_apply_status(
        limit=35,
        reset_hour=11,
        history_path=history_file,
        gmail_tracker=_FakeGmailTracker(None),
        now=now + timedelta(minutes=2),
    )
    assert status["source"] == "local"
    assert status["used"] == 2
    assert status["remaining"] == 33


def test_linkedin_confirmation_subject_matching():
    assert _is_linkedin_application_confirmation("Taylan, başvurunuz ABC şirketine gönderildi") is True
    assert _is_linkedin_application_confirmation("Your application was sent to Acme Corp") is True
    assert _is_linkedin_application_confirmation("You applied for Software Engineer at Acme") is True

    assert _is_linkedin_application_confirmation("Başvurunuz Calico Teknoloji tarafından görüntülendi") is False
    assert _is_linkedin_application_confirmation("Game Artist - Circle Games iş ilanına başvuru yapın") is False
    assert _is_linkedin_application_confirmation("Voodoo şirketi Uzaktan pozisyonu için işe alım yapıyor") is False


def test_main_blocks_36th_easy_apply(monkeypatch, capsys):
    jobs = [
        {"row_idx": 10, "title": "Dev 1", "company": "Co1", "score": 4.2, "link": "https://www.linkedin.com/jobs/view/1"},
        {"row_idx": 11, "title": "Dev 2", "company": "Co2", "score": 4.1, "link": "https://www.linkedin.com/jobs/view/2"},
        {"row_idx": 12, "title": "Dev 3", "company": "Co3", "score": 4.0, "link": "https://www.linkedin.com/jobs/view/3"},
    ]
    next_reset = datetime(2026, 12, 22, 11, 0, tzinfo=TZ_TR)
    calls = []
    recorded = []

    class _FakeCVEngine:
        profile = {"cv_preferences": {"mode": "catalog"}}

        def resolve_cv_for_job(self, job):
            return Path("Taylan_CV.pdf"), "catalog", "test"

    class _FakeEasyClient:
        def __init__(self, cv_path=None, allow_cv_upload=False):
            pass

        def has_valid_session(self):
            return True

        def apply_to_job(self, link, dry_run=False, human_in_the_loop=True, cv_path=None):
            calls.append(link)
            return {"success": True, "dry_run": False}

    monkeypatch.setattr(main, "CVEngine", _FakeCVEngine)
    monkeypatch.setattr(main, "LinkedInEasyApplyClient", _FakeEasyClient)
    monkeypatch.setattr(main, "get_eligible_jobs_for_application", lambda min_score, max_score, include_easy_apply_yok=False: list(jobs))
    monkeypatch.setattr(main, "update_job_status", lambda row_idx, status: True)
    monkeypatch.setattr(main, "record_easy_apply", lambda **kwargs: recorded.append(kwargs))
    monkeypatch.setattr(main.time, "sleep", lambda s: None)

    inputs = iter(["", "1"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))
    monkeypatch.setattr(
        main,
        "get_daily_easy_apply_status",
        lambda: {
            "used": 34,
            "limit": 35,
            "remaining": 1,
            "window_start": datetime(2026, 12, 21, 11, 0, tzinfo=TZ_TR),
            "next_reset": next_reset,
            "source": "gmail+local",
            "gmail_count": 34,
            "local_count": 0,
        },
    )

    main.run_autonomous_applications()
    out = capsys.readouterr().out
    assert calls == ["https://www.linkedin.com/jobs/view/1"]
    assert len(recorded) == 1 and recorded[0]["min_window_count"] == 35
    assert "35/35" in out
    assert "36. Easy Apply denenmeyecek" in out

    # Starting already at 35/35 must make 0 attempts
    calls.clear()
    inputs = iter(["", "1"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))
    monkeypatch.setattr(
        main,
        "get_daily_easy_apply_status",
        lambda: {
            "used": 35,
            "limit": 35,
            "remaining": 0,
            "window_start": datetime(2026, 12, 21, 11, 0, tzinfo=TZ_TR),
            "next_reset": next_reset,
            "source": "gmail+local",
            "gmail_count": 35,
            "local_count": 0,
        },
    )
    main.run_autonomous_applications()
    out2 = capsys.readouterr().out
    assert calls == []
    assert "36. Easy Apply denenmeyecek" in out2


def test_main_channel_2_external_runs_even_when_easy_apply_quota_full(monkeypatch, capsys):
    ext_jobs = [
        {
            "row_idx": 55,
            "title": "Software Engineer",
            "company": "Picus Security",
            "score": 4.1,
            "link": "https://www.linkedin.com/jobs/view/999",
            "status": "Easy Apply Yok",
        },
    ]
    next_reset = datetime(2026, 12, 22, 11, 0, tzinfo=TZ_TR)
    ext_calls = []
    status_updates = []
    recorded = []

    class _FakeCVEngine:
        profile = {"cv_preferences": {"mode": "catalog"}}

        def resolve_cv_for_job(self, job):
            return Path("Taylan_CV.pdf"), "catalog", "test"

    class _FakeExternalClient:
        def __init__(self, cv_path=None, cv_engine=None, cover_letter_dir=None):
            pass

        def has_valid_session(self):
            return True

        def apply_to_job(
            self,
            link,
            cv_path=None,
            job_meta=None,
            dry_run=False,
            human_in_the_loop=True,
            prompt_cover_letter_pdf=False,
        ):
            ext_calls.append((link, prompt_cover_letter_pdf))
            return {"success": True, "ats": "lever", "external_url": "https://jobs.lever.co/picus/123"}

    monkeypatch.setattr(main, "CVEngine", _FakeCVEngine)
    monkeypatch.setattr(main, "ExternalApplyClient", _FakeExternalClient)
    monkeypatch.setattr(
        main,
        "get_eligible_jobs_for_application",
        lambda min_score, max_score, include_easy_apply_yok=False: list(ext_jobs) if include_easy_apply_yok else [],
    )
    monkeypatch.setattr(main, "update_job_status", lambda row_idx, status: status_updates.append((row_idx, status)) or True)
    monkeypatch.setattr(main, "record_easy_apply", lambda **kwargs: recorded.append(kwargs))
    monkeypatch.setattr(
        main,
        "get_daily_easy_apply_status",
        lambda: {
            "used": 35,
            "limit": 35,
            "remaining": 0,
            "window_start": datetime(2026, 12, 21, 11, 0, tzinfo=TZ_TR),
            "next_reset": next_reset,
            "source": "gmail+local",
            "gmail_count": 35,
            "local_count": 0,
        },
    )
    inputs = iter(["", "2"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    main.run_autonomous_applications()
    out = capsys.readouterr().out
    assert ext_calls == [("https://www.linkedin.com/jobs/view/999", True)]
    assert status_updates == [(55, "Başvuruldu")]
    assert recorded == []
    assert "Önerilen CV : Taylan_CV.pdf" in out
    assert "CV Yolu     :" in out


def test_main_channel_2_cleans_temp_cover_letters_on_interrupt(monkeypatch, tmp_path, capsys):
    temp_dir = tmp_path / "temp_cover_letters"
    temp_dir.mkdir()
    stale_pdf = temp_dir / "old_cl.pdf"
    stale_pdf.write_bytes(b"%PDF-1.4 stale")
    active_pdf = temp_dir / "active_cl.pdf"

    ext_jobs = [
        {
            "row_idx": 77,
            "title": "Software Engineer",
            "company": "Acme",
            "score": 4.0,
            "link": "https://jobs.lever.co/acme/123",
            "status": "",
        },
    ]

    class _FakeCVEngine:
        profile = {"cv_preferences": {"mode": "catalog"}}

        def resolve_cv_for_job(self, job):
            return Path("Taylan_CV.pdf"), "catalog", "Katalog eşleme"

    class _InterruptingExternalClient:
        def __init__(self, cv_path=None, cv_engine=None, cover_letter_dir=None):
            pass

        def has_valid_session(self):
            return True

        def apply_to_job(self, *args, **kwargs):
            active_pdf.write_bytes(b"%PDF-1.4 active")
            raise KeyboardInterrupt()

    monkeypatch.setattr(main, "TEMP_COVER_LETTER_DIR", temp_dir)
    monkeypatch.setattr(main, "CVEngine", _FakeCVEngine)
    monkeypatch.setattr(main, "ExternalApplyClient", _InterruptingExternalClient)
    monkeypatch.setattr(
        main,
        "get_eligible_jobs_for_application",
        lambda min_score, max_score, include_easy_apply_yok=False: list(ext_jobs) if include_easy_apply_yok else [],
    )
    monkeypatch.setattr(
        main,
        "get_daily_easy_apply_status",
        lambda: {
            "used": 0,
            "limit": 35,
            "remaining": 35,
            "window_start": datetime(2026, 12, 21, 11, 0, tzinfo=TZ_TR),
            "next_reset": datetime(2026, 12, 22, 11, 0, tzinfo=TZ_TR),
            "source": "local",
            "gmail_count": None,
            "local_count": 0,
        },
    )
    inputs = iter(["", "2"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    try:
        main.run_autonomous_applications()
    except KeyboardInterrupt:
        pass

    out = capsys.readouterr().out
    assert list(temp_dir.glob("*.pdf")) == []
    assert "TEMİZLİK" in out
