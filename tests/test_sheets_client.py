from unittest.mock import MagicMock

from src.clients.sheets_client import (
    HEADER,
    _get_sheet,
    append_jobs,
    clear_unmarked_jobs,
    get_applied_jobs,
    get_eligible_jobs_for_application,
    update_job_status,
)


def _make_mock_ws(rows, row_count=100):
    ws = MagicMock()
    ws.row_count = row_count
    ws.get_all_values.return_value = rows
    return ws


def test_clear_unmarked_jobs_preserves_marked_rows_and_hyperlinks(monkeypatch):
    rows = [
        HEADER,
        [
            "Junior Game Developer",
            "Studio A",
            "gamedev",
            "ankara",
            "junior",
            4.2,
            '=HYPERLINK("https://www.linkedin.com/jobs/view/1"; "LinkedIn")',
            "2026-11-01",
            "Başvuruldu",
        ],
        [
            "Backend Developer",
            "Company B",
            "yazılım",
            "remote",
            "mid",
            "3,5",
            '=HYPERLINK("https://www.linkedin.com/jobs/view/2"; "LinkedIn")',
            "2026-11-02",
            "",
        ],
        [
            "Python Engineer",
            "Company C",
            "yazılım",
            "istanbul",
            "junior",
            "4,0",
            '=HYPERLINK("https://www.linkedin.com/jobs/view/3"; "LinkedIn")',
            "2026-11-03",
            "Süre Bitti",
        ],
        [
            "Automation Intern",
            "Company D",
            "diğer",
            "ankara",
            "entry",
            "2,5",
            '=HYPERLINK("https://www.linkedin.com/jobs/view/4"; "LinkedIn")',
            "2026-11-04",
            "   ",
        ],
    ]
    ws = _make_mock_ws(rows)
    monkeypatch.setattr("src.clients.sheets_client._get_sheet", lambda: ws)

    assert clear_unmarked_jobs() is True

    ws.batch_clear.assert_called_once_with(["A2:I5"])
    ws.update.assert_called_once()
    _, kwargs = ws.update.call_args
    assert kwargs["range_name"] == "A2:I3"
    assert kwargs["value_input_option"] == "USER_ENTERED"
    written = kwargs["values"]
    assert len(written) == 2
    assert written[0][0] == "Junior Game Developer"
    assert written[0][5] == "4,2"
    assert written[0][6] == '=HYPERLINK("https://www.linkedin.com/jobs/view/1"; "LinkedIn")'
    assert written[0][8] == "Başvuruldu"
    assert written[1][0] == "Python Engineer"
    assert written[1][6] == '=HYPERLINK("https://www.linkedin.com/jobs/view/3"; "LinkedIn")'
    assert written[1][8] == "Süre Bitti"


def test_clear_unmarked_jobs_drops_orphan_blank_status_row(monkeypatch):
    rows = [
        HEADER,
        ["", "", "", "", "", "", "", "", "Başvuruldu"],
        [
            "Real Job",
            "Studio X",
            "gamedev",
            "ankara",
            "junior",
            "4,5",
            '=HYPERLINK("https://www.linkedin.com/jobs/view/10"; "LinkedIn")',
            "2026-11-05",
            "Başvuruldu",
        ],
    ]
    ws = _make_mock_ws(rows)
    monkeypatch.setattr("src.clients.sheets_client._get_sheet", lambda: ws)

    assert clear_unmarked_jobs() is True

    ws.batch_clear.assert_called_once_with(["A2:I3"])
    ws.update.assert_called_once()
    _, kwargs = ws.update.call_args
    assert kwargs["range_name"] == "A2:I2"
    assert len(kwargs["values"]) == 1
    assert kwargs["values"][0][0] == "Real Job"


def test_clear_unmarked_jobs_all_unmarked(monkeypatch):
    rows = [
        HEADER,
        ["Job 1", "Co 1", "yazılım", "ankara", "junior", "3,0", "https://www.linkedin.com/jobs/view/1", "2026-11-01", ""],
        ["Job 2", "Co 2", "gamedev", "remote", "junior", "4,0", "https://www.linkedin.com/jobs/view/2", "2026-11-02", ""],
    ]
    ws = _make_mock_ws(rows)
    monkeypatch.setattr("src.clients.sheets_client._get_sheet", lambda: ws)

    assert clear_unmarked_jobs() is True

    ws.batch_clear.assert_called_once_with(["A2:I3"])
    ws.update.assert_not_called()


def test_clear_unmarked_jobs_all_marked_noop(monkeypatch):
    rows = [
        HEADER,
        ["Job 1", "Co 1", "yazılım", "ankara", "junior", "3,0", "https://www.linkedin.com/jobs/view/1", "2026-11-01", "Başvuruldu"],
        ["Job 2", "Co 2", "gamedev", "remote", "junior", "4,0", "https://www.linkedin.com/jobs/view/2", "2026-11-02", "Reddedildi"],
    ]
    ws = _make_mock_ws(rows)
    monkeypatch.setattr("src.clients.sheets_client._get_sheet", lambda: ws)

    assert clear_unmarked_jobs() is True

    ws.batch_clear.assert_not_called()
    ws.update.assert_not_called()


def test_append_jobs_writes_after_preserved_rows_never_overwrites(monkeypatch):
    existing_rows = [
        HEADER,
        [
            "Marked Job 1", "Co A", "gamedev", "ankara", "junior", "4,5",
            '=HYPERLINK("https://www.linkedin.com/jobs/view/100"; "LinkedIn")',
            "2026-11-01", "Başvuruldu",
        ],
        [
            "Marked Job 2", "Co B", "yazılım", "remote", "junior", "4,0",
            '=HYPERLINK("https://www.linkedin.com/jobs/view/200"; "LinkedIn")',
            "2026-11-02", "Süre Bitti",
        ],
    ]
    ws = _make_mock_ws(existing_rows, row_count=100)
    monkeypatch.setattr("src.clients.sheets_client._get_sheet", lambda: ws)

    jobs = [
        {"title": "Marked Job 1", "company": "Co A", "link": "https://www.linkedin.com/jobs/view/100", "total_score": 4.5},
        {"title": "New Job 1", "company": "Co C", "link": "https://www.linkedin.com/jobs/view/300", "total_score": 5.0},
        {"title": "New Job 2", "company": "Co D", "link": "https://www.linkedin.com/jobs/view/400", "total_score": 4.2},
    ]

    added, dupes = append_jobs(jobs)
    assert added == 2
    assert dupes == 1
    ws.append_rows.assert_not_called()
    ws.add_rows.assert_not_called()
    ws.update.assert_called_once()
    _, kwargs = ws.update.call_args
    assert kwargs["range_name"] == "A4:I5"
    assert kwargs["value_input_option"] == "USER_ENTERED"
    assert len(kwargs["values"]) == 2
    assert kwargs["values"][0][0] == "New Job 1"
    assert kwargs["values"][1][0] == "New Job 2"


def test_append_jobs_expands_grid_when_needed(monkeypatch):
    existing_rows = [
        HEADER,
        [
            "Marked Job", "Co A", "gamedev", "ankara", "junior", "4,5",
            '=HYPERLINK("https://www.linkedin.com/jobs/view/1"; "LinkedIn")',
            "2026-11-01", "Başvuruldu",
        ],
    ]
    ws = _make_mock_ws(existing_rows, row_count=3)
    monkeypatch.setattr("src.clients.sheets_client._get_sheet", lambda: ws)

    jobs = [
        {"title": "New 1", "company": "Co 1", "link": "https://www.linkedin.com/jobs/view/2", "total_score": 4.0},
        {"title": "New 2", "company": "Co 2", "link": "https://www.linkedin.com/jobs/view/3", "total_score": 4.1},
        {"title": "New 3", "company": "Co 3", "link": "https://www.linkedin.com/jobs/view/4", "total_score": 4.2},
    ]

    added, dupes = append_jobs(jobs)
    assert added == 3
    assert dupes == 0
    ws.add_rows.assert_called_once_with(2)  # end_row=5, row_count=3 -> add 2
    _, kwargs = ws.update.call_args
    assert kwargs["range_name"] == "A3:I5"


def test_easy_apply_yok_excluded_from_eligible_jobs(monkeypatch):
    rows = [
        HEADER,
        [
            "External Job", "Co A", "yazılım", "ankara", "junior", "4,0",
            '=HYPERLINK("https://www.linkedin.com/jobs/view/11"; "LinkedIn")',
            "2026-11-01", "Easy Apply Yok",
        ],
        [
            "Open Job", "Co B", "gamedev", "ankara", "junior", "4,0",
            '=HYPERLINK("https://www.linkedin.com/jobs/view/12"; "LinkedIn")',
            "2026-11-02", "",
        ],
    ]
    ws = _make_mock_ws(rows)
    monkeypatch.setattr("src.clients.sheets_client._get_sheet", lambda: ws)

    eligible = get_eligible_jobs_for_application(min_score=3.3, max_score=4.3)
    assert len(eligible) == 1
    assert eligible[0]["title"] == "Open Job"


def test_update_job_status_refreshes_validation_and_retries_for_easy_apply_yok(monkeypatch):
    ws = _make_mock_ws([HEADER], row_count=50)
    ws.id = 0
    ws.update.side_effect = [
        Exception("Invalid requests[0].updateCells: cell violates data validation rules"),
        None,
    ]
    monkeypatch.setattr("src.clients.sheets_client._get_sheet", lambda: ws)

    assert update_job_status(2, "Easy Apply Yok") is True
    assert ws.spreadsheet.batch_update.call_count == 1
    assert ws.update.call_count == 2
    _, kwargs = ws.update.call_args
    assert kwargs["range_name"] == "I2"
    assert kwargs["values"] == [["Easy Apply Yok"]]


def test_get_sheet_retries_on_transient_timeout(monkeypatch):
    ws = _make_mock_ws([HEADER])
    ws.row_values.return_value = HEADER
    sh = MagicMock()
    sh.sheet1 = ws

    gc_fail = MagicMock()
    gc_fail.open_by_key.side_effect = TimeoutError("Connection to sheets.googleapis.com timed out")
    gc_ok = MagicMock()
    gc_ok.open_by_key.return_value = sh

    authorize_mock = MagicMock(side_effect=[gc_fail, gc_ok])
    sleep_mock = MagicMock()

    monkeypatch.setattr("src.clients.sheets_client.SPREADSHEET_ID", "fake-sheet-id")
    monkeypatch.setattr("src.clients.sheets_client.Credentials.from_service_account_file", lambda *a, **kw: object())
    monkeypatch.setattr("src.clients.sheets_client.gspread.authorize", authorize_mock)
    monkeypatch.setattr("src.clients.sheets_client.time.sleep", sleep_mock)

    result = _get_sheet(retries=3)
    assert result is ws
    assert authorize_mock.call_count == 2
    sleep_mock.assert_called_once_with(1)


def test_get_eligible_jobs_include_easy_apply_yok_flag(monkeypatch):
    rows = [
        HEADER,
        ["Easy Apply Job", "Co A", "yazılım", "ankara", "junior", "4,0", '=HYPERLINK("https://www.linkedin.com/jobs/view/1"; "LinkedIn")', "2026-12-20", ""],
        ["External Job", "Co B", "yazılım", "ankara", "junior", "4,1", '=HYPERLINK("https://www.linkedin.com/jobs/view/2"; "LinkedIn")', "2026-12-20", "Easy Apply Yok"],
        ["Done Job", "Co C", "yazılım", "ankara", "junior", "4,2", '=HYPERLINK("https://www.linkedin.com/jobs/view/3"; "LinkedIn")', "2026-12-20", "Başvuruldu"],
        ["Expired Job", "Co D", "yazılım", "ankara", "junior", "4,3", '=HYPERLINK("https://www.linkedin.com/jobs/view/4"; "LinkedIn")', "2026-12-20", "Süre Bitti"],
    ]
    ws = _make_mock_ws(rows)
    monkeypatch.setattr("src.clients.sheets_client._get_sheet", lambda: ws)

    default_jobs = get_eligible_jobs_for_application(min_score=3.3, max_score=4.3)
    assert [j["title"] for j in default_jobs] == ["Easy Apply Job"]

    ext_jobs = get_eligible_jobs_for_application(min_score=3.3, max_score=4.3, include_easy_apply_yok=True)
    assert [j["title"] for j in ext_jobs] == ["Easy Apply Job", "External Job"]


def test_get_applied_jobs_excludes_non_applied_statuses(monkeypatch):
    rows = [
        HEADER,
        ["Applied Job", "Co A", "yazılım", "ankara", "junior", "4,0", "https://www.linkedin.com/jobs/view/1", "2026-12-20", "Başvuruldu"],
        ["Rejected Job", "Co B", "yazılım", "ankara", "junior", "4,0", "https://www.linkedin.com/jobs/view/2", "2026-12-20", "Reddedildi"],
        ["External Only", "Co C", "yazılım", "ankara", "junior", "4,0", "https://www.linkedin.com/jobs/view/3", "2026-12-20", "Easy Apply Yok"],
        ["Expired Job", "Co D", "yazılım", "ankara", "junior", "4,0", "https://www.linkedin.com/jobs/view/4", "2026-12-20", "Süre Bitti"],
        ["Favorite Job", "Co E", "yazılım", "ankara", "junior", "4,0", "https://www.linkedin.com/jobs/view/5", "2026-12-20", "Favori"],
        ["Blank Job", "Co F", "yazılım", "ankara", "junior", "4,0", "https://www.linkedin.com/jobs/view/6", "2026-12-20", ""],
    ]
    ws = _make_mock_ws(rows)
    monkeypatch.setattr("src.clients.sheets_client._get_sheet", lambda: ws)

    applied = get_applied_jobs()
    assert [j["title"] for j in applied] == ["Applied Job", "Rejected Job"]
