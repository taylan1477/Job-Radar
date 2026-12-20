from pathlib import Path
import pytest

from src.core.cv_engine import CVEngine


@pytest.fixture
def cv_engine(tmp_path):
    """Temiz klonlarda da çalışabilen izole CVEngine fixture'ı."""
    catalog_dir = tmp_path / "catalog"
    catalog_dir.mkdir()
    (catalog_dir / "Candidate_Game_Simulation_CV.pdf").write_bytes(b"%PDF-1.4 game")
    (catalog_dir / "Candidate_Automation_AI_CV.pdf").write_bytes(b"%PDF-1.4 ai")
    (catalog_dir / "Candidate_Software_Systems_CV.pdf").write_bytes(b"%PDF-1.4 sw")

    output_dir = tmp_path / "generated"
    profile_path = Path("cv_profile.example.yaml")
    return CVEngine(catalog_dir=catalog_dir, output_dir=output_dir, profile_path=profile_path)


def test_hybrid_routing_high_score(cv_engine, monkeypatch):
    """Skor >= 4.0 olan VIP ilanların otomatik olarak Mod 2 (Sıcak JIT) seçtiğini doğrular."""
    monkeypatch.setattr(cv_engine, "generate_tailored_cv", lambda job: Path("mock_tailored.pdf"))

    job = {
        "title": "Senior Game Developer",
        "company": "Dream Games",
        "score": 4.5,
        "link": "https://www.linkedin.com/jobs/view/12345",
        "field": "Game"
    }

    path, mode, reason = cv_engine.resolve_cv_for_job(job)
    assert mode == "Mod 2 (İlana Özel Sıcak CV)"
    assert "VIP İlan" in reason
    assert path.name == "mock_tailored.pdf"


def test_hybrid_routing_external_job(cv_engine, monkeypatch):
    """LinkedIn dışı (Easy Apply olmayan) ilanların otomatik olarak Mod 2 seçtiğini doğrular."""
    monkeypatch.setattr(cv_engine, "generate_tailored_cv", lambda job: Path("mock_tailored.pdf"))

    job = {
        "title": "Backend Developer",
        "company": "KariyerNet Co",
        "score": 3.2,
        "link": "https://www.kariyer.net/is-ilani/12345",
        "field": "Software"
    }

    path, mode, reason = cv_engine.resolve_cv_for_job(job)
    assert mode == "Mod 2 (İlana Özel Sıcak CV)"
    assert "Harici İlan" in reason
    assert path.name == "mock_tailored.pdf"


def test_hybrid_routing_standard_easy_apply(cv_engine, monkeypatch):
    """Skor < 4.0 ve Easy Apply olan ilanların hızlı Mod 1 (Katalog) seçtiğini doğrular."""
    monkeypatch.setattr(cv_engine, "match_catalog_cv", lambda job: Path("mock_catalog.pdf"))

    job = {
        "title": "Junior Python Developer",
        "company": "Tech Corp",
        "score": 3.5,
        "link": "https://www.linkedin.com/jobs/view/99999",
        "field": "Automation"
    }

    path, mode, reason = cv_engine.resolve_cv_for_job(job)
    assert mode == "Mod 1 (Katalog Eşleme)"
    assert "Standart LinkedIn Easy Apply" in reason
    assert path.name == "mock_catalog.pdf"


def test_forced_modes(cv_engine, monkeypatch):
    """Zorunlu force_mode parametresinin doğru çalıştığını doğrular."""
    monkeypatch.setattr(cv_engine, "match_catalog_cv", lambda job: Path("catalog.pdf"))
    monkeypatch.setattr(cv_engine, "generate_tailored_cv", lambda job: Path("tailored.pdf"))

    job = {"title": "Developer", "score": 4.8, "link": "https://www.kariyer.net/1"}
    p1, m1, _ = cv_engine.resolve_cv_for_job(job, force_mode="catalog")
    assert m1 == "Mod 1 (Katalog Eşleme)"
    assert p1.name == "catalog.pdf"

    job_low = {"title": "Developer", "score": 2.5, "link": "https://www.linkedin.com/1"}
    p2, m2, _ = cv_engine.resolve_cv_for_job(job_low, force_mode="tailored")
    assert m2 == "Mod 2 (İlana Özel Sıcak CV)"
    assert p2.name == "tailored.pdf"


def test_catalog_matching(cv_engine):
    """Katalog eşleştirmesinin oyun, yapay zeka ve genel yazılım için doğru PDF'i seçtiğini doğrular."""
    game_job = {"title": "Unity Game Developer", "field": "GameDev", "description": "Physics and 3D gameplay"}
    game_cv = cv_engine.match_catalog_cv(game_job)
    assert "Game_Simulation" in game_cv.name

    ai_job = {"title": "AI & Automation Engineer", "field": "AI", "description": "Web scraping, computer vision and PyTorch"}
    ai_cv = cv_engine.match_catalog_cv(ai_job)
    assert "Automation_AI" in ai_cv.name

    backend_job = {"title": "Java Spring Boot Developer", "field": "Software", "description": "PostgreSQL and REST APIs"}
    backend_cv = cv_engine.match_catalog_cv(backend_job)
    assert "Software_Systems" in backend_cv.name


def test_skill_positioning_rules(cv_engine):
    """Bilinen yetkinlikler Proficient, ilandaki bilinmeyen yetkinlikler Intermediate olmalıdır."""
    job_text = "we are looking for a go, kotlin developer with strong c#, python and docker knowledge using aws and redis"
    proficient, intermediate = cv_engine._position_skills_for_job(job_text)

    assert any("C#" in s for s in proficient)
    assert any("Python" in s for s in proficient)
    assert any("Docker" in s for s in proficient)

    assert any("GO" in s.upper() for s in intermediate)
    assert any("KOTLIN" in s.upper() for s in intermediate)
    assert any("AWS" in s.upper() for s in intermediate)
    assert any("REDIS" in s.upper() for s in intermediate)


def test_top_projects_selection(cv_engine):
    """Proje havuzundan ilanın alanına göre en uygun projelerin öne çıkarıldığını doğrular."""
    game_projects = cv_engine._select_top_projects("unity c# multiplayer combat burst job system", "gamedev")
    assert len(game_projects) >= 1
    assert game_projects[0]["id"] == "sample_game_sim"

    backend_projects = cv_engine._select_top_projects("java spring boot postgresql ffmpeg desktop", "software")
    assert len(backend_projects) >= 1
    assert backend_projects[0]["id"] == "sample_backend_suite"


def test_pdf_compilation(cv_engine):
    """Playwright Headless ile ağ izolasyonlu gerçek A4 PDF derleme testini doğrular."""
    job = {
        "title": "Fullstack Software Engineer",
        "company": "Test Company",
        "field": "Software",
        "description": "Looking for Python, Playwright and PostgreSQL developer",
        "score": 4.2,
        "link": "https://www.linkedin.com/jobs/view/123"
    }

    pdf_path = cv_engine.generate_tailored_cv(job)
    assert pdf_path.exists()
    assert pdf_path.stat().st_size > 5000
