import html
import os
import re
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from urllib.parse import urlparse

import yaml
from playwright.sync_api import sync_playwright

from src.utils.config import TEMP_COVER_LETTER_DIR
from src.utils.text_norm import normalize_tr

logger = logging.getLogger(__name__)

# Base Paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CATALOG_PDF_DIR = PROJECT_ROOT / "cv_suite" / "Humanized_CV" / "pdf"
GENERATED_PDF_DIR = PROJECT_ROOT / "cv_suite" / "generated"
DEFAULT_PROFILE_PATH = PROJECT_ROOT / "cv_profile.yaml"
EXAMPLE_PROFILE_PATH = PROJECT_ROOT / "cv_profile.example.yaml"


def clear_temp_cover_letters(output_dir: Path = TEMP_COVER_LETTER_DIR) -> int:
    """Geçici Cover Letter klasöründeki yalnızca .pdf dosyalarını güvenle siler."""
    target = Path(output_dir)
    if not target.exists() or not target.is_dir():
        return 0
    removed = 0
    for pdf_file in target.glob("*.pdf"):
        if not pdf_file.is_file():
            continue
        try:
            pdf_file.unlink()
            removed += 1
        except OSError as e:
            logger.warning(f"Geçici Cover Letter silinemedi ({pdf_file.name}): {e}")
    return removed

# Windows reserved filenames
_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}

# Projects are loaded dynamically from cv_profile.yaml (fallback: cv_profile.example.yaml).
# Kept as an empty list for backwards-compatible imports without storing PII in source code.
MASTER_PROJECTS: List[Dict[str, Any]] = []

# Generic technology lexicon (no PII)
KNOWN_SKILLS = {
    "c#", "python", "java", "c++", "typescript", "javascript", "sql", "bash", "powershell",
    "unity", "unity 3d", "unity 2d", "dots", "burst compiler", "job system", "unreal engine", "fishnet", "physics",
    ".net", "asp.net core", "javafx", "spring boot", "react native", "expo", "supabase", "rest api", "restful", "rest apis",
    "playwright", "selenium", "pydantic", "scikit-learn", "pytorch", "opencv", "computer vision", "machine learning",
    "docker", "postgresql", "sqlite", "ffmpeg", "git", "github", "linux", "ubuntu", "wsl2", "oop", "solid", "multithreading"
}

# Controlled Embellishment / Skill Positioning Lexicon
# Job-required unknown skills that can be positioned as "Intermediate / Working Knowledge"
POSITIONABLE_UNKNOWN_SKILLS = [
    "kotlin", "swift", "flutter", "go", "golang", "rust", "aws", "azure", "gcp",
    "redis", "graphql", "rabbitmq", "kafka", "kubernetes", "ci/cd", "jenkins",
    "microservices", "mongodb", "elasticsearch", "node.js", "vue", "angular",
    "tailwind", "next.js", "fastapi", "django", "flask"
]


def _safe_href(url: str) -> str:
    """Yalnızca güvenli URL şemalarına (https, http, mailto) izin verir."""
    if not url:
        return ""
    raw = str(url).strip()
    if any(c in raw for c in ("\r", "\n", "\x00")):
        return ""
    parsed = urlparse(raw)
    if parsed.scheme.lower() in ("https", "http") and parsed.netloc:
        return html.escape(raw, quote=True)
    if parsed.scheme.lower() == "mailto" and parsed.path and "@" in parsed.path:
        return html.escape(raw, quote=True)
    return ""


_TR_ASCII_TABLE = str.maketrans("çğıİöşüÇĞÖŞÜ", "cgiIosuCGOSU")


def _sanitize_filename_segment(value: str, fallback: str, max_len: int = 30) -> str:
    """Dosya adı bileşenini Türkçe->ASCII dönüşümü ve Windows kurallarına göre temizler."""
    text = str(value or "").strip().translate(_TR_ASCII_TABLE)
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", text)
    cleaned = re.sub(r"_+", "_", cleaned)[:max_len].strip("_-")
    if not cleaned or cleaned.upper() in _WINDOWS_RESERVED_NAMES:
        return fallback
    return cleaned


class CVEngine:
    """
    Job Radar Dinamik CV Seçim ve İlana Özel JIT PDF Üretim Motoru.

    İki Temel Mod Barındırır:
    - Mod 1 (Catalog Matcher): cv_suite/Humanized_CV/pdf/ altındaki 3 uzmanlaşmış
      İngilizce CV arasından role en uygun olanı seçer (0ms gecikme).
    - Mod 2 (JIT Tailored Generator): Skor >= 4.0 (VIP) veya LinkedIn dışı harici
      ilanlar için cv_profile.yaml içindeki projelerden beslenerek ilana özel A4 tek sayfa
      ATS uyumlu PDF üretir (< 0.8s, Playwright Headless).
    """

    def __init__(
        self,
        catalog_dir: Path = CATALOG_PDF_DIR,
        output_dir: Path = GENERATED_PDF_DIR,
        profile_path: Optional[Path] = None,
    ):
        self.catalog_dir = Path(catalog_dir)
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.profile = self._load_profile(profile_path)
        self.projects: List[Dict[str, Any]] = self._load_projects()
        self.known_skills = self._load_known_skills()

    def _load_profile(self, profile_path: Optional[Path]) -> Dict[str, Any]:
        """Aday profilini cv_profile.yaml (yoksa cv_profile.example.yaml) üzerinden yükler."""
        candidates: List[Path] = []
        if profile_path is not None:
            candidates.append(Path(profile_path))
        else:
            candidates.extend([DEFAULT_PROFILE_PATH, EXAMPLE_PROFILE_PATH])

        for path in candidates:
            if path.exists():
                try:
                    data = yaml.safe_load(path.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        return data
                except Exception as e:
                    logger.warning(f"CV profili okunamadı ({path}): {e}")
        return {}

    def _load_projects(self) -> List[Dict[str, Any]]:
        """Proje havuzunu profilden yükler."""
        raw_projects = self.profile.get("projects")
        if isinstance(raw_projects, list) and raw_projects:
            return [p for p in raw_projects if isinstance(p, dict) and p.get("title")]
        return list(MASTER_PROJECTS)

    def _load_known_skills(self) -> set:
        """Bilinen yetkinlikleri profilden ve genel sözlükten derler."""
        skills = set()
        raw_known = self.profile.get("known_skills")
        if isinstance(raw_known, list) and raw_known:
            for item in raw_known:
                if isinstance(item, str) and item.strip():
                    skills.add(item.strip().lower())
        else:
            skills.update(KNOWN_SKILLS)
        return skills

    def _candidate_prefix(self) -> str:
        """Üretilen PDF dosya adı için aday adı önekini döndürür."""
        full_name = str(self.profile.get("personal_info", {}).get("full_name", "") or "").strip()
        if not full_name:
            return "Candidate"
        parts = full_name.split()
        short = f"{parts[0]}_{parts[-1]}" if len(parts) >= 2 else parts[0]
        return _sanitize_filename_segment(short, "Candidate", max_len=30)

    def resolve_cv_for_job(self, job: Dict[str, Any], force_mode: Optional[str] = None) -> Tuple[Path, str, str]:
        """
        Verilen ilan için kullanıcı kurallarına ve hibrit karar matrisine göre
        en doğru CV'yi belirler veya anında üretir.

        Dönüş: (cv_dosya_yolu, mod_adı, gerekçe)
        """
        score = float(job.get("score") or 0.0)
        link = str(job.get("link") or "").strip()
        parsed_link = urlparse(link)
        host = (parsed_link.hostname or "").lower()
        is_easy_apply = (
            parsed_link.scheme == "https"
            and "@" not in parsed_link.netloc
            and (host == "linkedin.com" or host.endswith(".linkedin.com"))
        )

        # 1. Zorunlu mod veya profil tercihi kontrolü
        profile_mode = str(self.profile.get("cv_preferences", {}).get("mode") or "hybrid").strip().lower()
        effective_mode = (force_mode or profile_mode).strip().lower()

        if effective_mode == "catalog":
            cv_path = self.match_catalog_cv(job)
            reason = (
                "Manuel zorunlu katalog seçimi"
                if force_mode
                else "Profil ayarı (catalog) -> Katalog CV Eşleme"
            )
            return cv_path, "Mod 1 (Katalog Eşleme)", reason
        elif effective_mode == "tailored":
            cv_path = self.generate_tailored_cv(job)
            reason = (
                "Manuel zorunlu sıcak CV üretimi"
                if force_mode
                else "Profil ayarı (tailored) -> Özel JIT Derleme"
            )
            return cv_path, "Mod 2 (İlana Özel Sıcak CV)", reason

        # 2. Otomatik Hibrit Karar Matrisi
        if score >= 4.0:
            cv_path = self.generate_tailored_cv(job)
            reason = f"VIP İlan (Skor: {score:.1f} >= 4.0) -> Özel JIT Derleme"
            return cv_path, "Mod 2 (İlana Özel Sıcak CV)", reason
        elif not is_easy_apply:
            cv_path = self.generate_tailored_cv(job)
            reason = "Harici İlan / İK E-Postası (Kolay Başvuru Değil) -> Özel JIT Derleme"
            return cv_path, "Mod 2 (İlana Özel Sıcak CV)", reason
        else:
            cv_path = self.match_catalog_cv(job)
            reason = f"Standart LinkedIn Easy Apply (Skor: {score:.1f} < 4.0) -> Hızlı Katalog Eşleme"
            return cv_path, "Mod 1 (Katalog Eşleme)", reason

    def _find_catalog_pdf(self, keyword: str) -> Optional[Path]:
        """Katalog klasöründe anahtar kelimeyi içeren ilk İngilizce PDF'i bulur."""
        if not self.catalog_dir.exists():
            return None
        matches = sorted(
            p for p in self.catalog_dir.glob("*.pdf")
            if keyword.lower() in p.name.lower() and "_tr" not in p.name.lower()
        )
        return matches[0] if matches else None

    def match_catalog_cv(self, job: Dict[str, Any]) -> Path:
        """
        Mod 1: İlanın başlık, alan ve açıklama metnini analiz ederek
        mevcut 4 İngilizce katalog CV'sinden en doğrusunu döndürür.
        """
        def _to_ascii_norm(val: Any) -> str:
            return normalize_tr(str(val or "")).translate(_TR_ASCII_TABLE).strip()

        def _count_kw(text: str, keywords: List[str]) -> int:
            return sum(
                len(re.findall(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", text))
                for kw in keywords
            )

        title = _to_ascii_norm(job.get("title", ""))
        field_norm = _to_ascii_norm(job.get("field", ""))
        desc = _to_ascii_norm(job.get("description", ""))
        full_text = f"{title} {field_norm} {desc}"

        game_keywords = [
            "game", "oyun", "unity", "unreal", "godot", "simulation", "simulasyon",
            "physics", "gameplay", "3d", "2d", "shader", "gamedev", "savunma",
            "defense", "sistem entegrasyon", "system integration", "middleware", "dds", "hla",
        ]
        it_sys_keywords = [
            "sysadmin", "system administrator", "sistem yoneticisi", "sistem uzmani",
            "network", "ag muhendisi", "ag uzmani", "noc", "sre", "devops",
            "infrastructure", "altyapi", "it operations", "it operasyon",
            "it specialist", "it support", "bilgi islem", "linux administrator",
            "windows server", "active directory", "helpdesk", "application support",
            "uygulama destek", "support engineer", "destek muhendisi",
            "erp", "sap", "scada", "plc", "rpa", "wms", "endustriyel otomasyon",
            "industrial automation", "veri merkezi", "data center", "server admin",
            "saha muhendisi", "field engineer",
        ]
        ai_auto_keywords = [
            "ai", "yapay zeka", "artificial intelligence", "machine learning",
            "deep learning", "derin ogrenme", "llm", "nlp", "computer vision",
            "goruntu isleme", "goruntulu", "pytorch", "tensorflow", "scraping",
            "kazima", "crawler", "bot", "data engineer", "veri muhendisi",
            "data scientist", "data mining", "veri madenciligi", "data analyst",
            "veri analisti", "etl", "bi developer", "is zekasi", "test automation",
            "sdet", "playwright", "selenium", "automation", "otomasyon",
        ]

        game_score = _count_kw(full_text, game_keywords) + (5 if field_norm in ("gamedev", "savunma_simulasyon") else 0)
        it_sys_score = _count_kw(full_text, it_sys_keywords) + (5 if field_norm in ("sistem_network", "endustriyel_otomasyon") else 0)
        ai_score = _count_kw(full_text, ai_auto_keywords) + (3 if field_norm == "veri_bi" else 0)

        candidates = [
            (game_score, "Game_Simulation"),
            (it_sys_score, "IT_Systems_Automation"),
            (ai_score, "Automation_AI"),
        ]
        best_score, best_keyword = max(candidates, key=lambda item: item[0])

        if best_score > 0:
            target = self._find_catalog_pdf(best_keyword)
            if target:
                return target

        target = self._find_catalog_pdf("Software_Systems")
        if target:
            return target

        if self.catalog_dir.exists():
            for pdf_file in sorted(self.catalog_dir.glob("*.pdf")):
                return pdf_file

        raise FileNotFoundError(f"Katalog CV klasöründe ({self.catalog_dir}) PDF bulunamadı.")

    def generate_tailored_cv(self, job: Dict[str, Any]) -> Path:
        """
        Mod 2: İlandaki gereksinimleri analiz eder, profildeki en uygun 3 projeyi seçer,
        kontrollü yetkinlik konumlandırmasını uygular ve Playwright ile A4 tek sayfa PDF derler.
        """
        job_title = str(job.get("title", "Software Engineer") or "Software Engineer").strip()
        company = str(job.get("company", "Company") or "Company").strip()
        desc = str(job.get("description", "") or "")
        field = str(job.get("field", "Software") or "Software")

        # Katı dosya adı sanitizasyonu ve Path Traversal koruması
        prefix = self._candidate_prefix()
        safe_role = _sanitize_filename_segment(job_title, "Role", max_len=30)
        safe_company = _sanitize_filename_segment(company, "Company", max_len=25)
        output_filename = f"{prefix}_{safe_role}_{safe_company}.pdf"

        resolved_dir = self.output_dir.resolve()
        output_path = (resolved_dir / output_filename).resolve()
        if not output_path.is_relative_to(resolved_dir):
            raise ValueError(f"Güvenlik: Geçersiz çıktı dosya yolu tespit edildi: {output_filename}")

        # Eğer aynı ilan için daha önce üretildiyse tekrar üretme
        if output_path.exists() and output_path.stat().st_size > 1000:
            logger.info(f"Önceden üretilmiş JIT CV kullanılıyor: {output_path.name}")
            return output_path

        # 1. İlan metni analizi & Anahtar kelime tespiti
        norm_text = normalize_tr(f"{job_title} {field} {desc}").lower()

        # 2. Yetkinlik Konumlandırma (Bilinen -> Proficient, Bilinmeyen -> Intermediate)
        proficient_skills, intermediate_skills = self._position_skills_for_job(norm_text)

        # 3. En Uygun 3 Projeyi Seç
        selected_projects = self._select_top_projects(norm_text, field)

        # 4. Aday Unvanını İlana Göre Özelleştir
        headline_title = self._craft_candidate_title(job_title, field)

        # 5. HTML İçeriğini Oluştur (XSS/HTML Injection korumalı)
        html_content = self._render_cv_html(
            headline_title=headline_title,
            projects=selected_projects,
            proficient_skills=proficient_skills,
            intermediate_skills=intermediate_skills,
            field=field
        )

        # 6. Playwright Headless ile PDF Derle (ağ izolasyonlu)
        self._compile_html_to_pdf(html_content, output_path)

        return output_path

    def _position_skills_for_job(self, norm_text: str) -> Tuple[List[str], List[str]]:
        """
        Yetkinlik Konumlandırma Kuralı:
        - Adayın bildiği beceriler -> Proficient / Advanced
        - İlanın talep ettiği ancak adayın doğrudan listesinde olmayanlar -> Intermediate / Working Knowledge
        """
        matched_known = set()
        for skill in self.known_skills:
            if re.search(r"\b" + re.escape(skill) + r"\b", norm_text):
                matched_known.add(skill)

        # Varsayılan temel yetkinlikler (yalnızca profilde bulunanlar veya genel çekirdek)
        core_defaults = {"c#", "python", "sql", "git", "docker", "oop"} & self.known_skills
        if not core_defaults:
            core_defaults = set(sorted(self.known_skills)[:6])
        matched_known.update(core_defaults)

        matched_unknown = []
        for unk in POSITIONABLE_UNKNOWN_SKILLS:
            if re.search(r"\b" + re.escape(unk) + r"\b", norm_text) and unk not in self.known_skills:
                matched_unknown.append(unk)

        format_map = {
            "c#": "C#", "python": "Python", "java": "Java", "c++": "C++",
            "typescript": "TypeScript", "javascript": "JavaScript", "sql": "SQL (PostgreSQL, SQLite)",
            "bash": "Bash", "powershell": "PowerShell", "unity": "Unity (2D/3D)", "unity 3d": "Unity 3D",
            "dots": "Unity DOTS (Job System, Burst)", "unreal engine": "Unreal Engine",
            "fishnet": "FishNet Networking", ".net": ".NET / ASP.NET Core", "asp.net core": "ASP.NET Core",
            "javafx": "JavaFX", "spring boot": "Spring Boot", "react native": "React Native (Expo)",
            "supabase": "Supabase", "rest api": "RESTful APIs", "rest apis": "RESTful APIs",
            "playwright": "Playwright", "selenium": "Selenium", "pydantic": "Pydantic",
            "scikit-learn": "Scikit-learn", "pytorch": "PyTorch", "opencv": "OpenCV",
            "docker": "Docker", "postgresql": "PostgreSQL", "sqlite": "SQLite",
            "ffmpeg": "FFmpeg", "git": "Git / GitHub", "linux": "Linux (Ubuntu/WSL2)",
            "oop": "OOP & Clean Architecture", "solid": "SOLID Principles", "multithreading": "Multi-threading"
        }

        proficient = [format_map.get(s, s.title()) for s in sorted(matched_known)]
        intermediate = [s.upper() if len(s) <= 4 else s.title() for s in sorted(set(matched_unknown))]

        return proficient, intermediate

    def _select_top_projects(self, norm_text: str, field: str) -> List[Dict[str, Any]]:
        """Proje havuzundan ilana en yüksek anahtar kelime eşleşmesine sahip en fazla 3 tanesini seçer."""
        if not self.projects:
            return []

        scored_projects = []
        field_norm = normalize_tr(field).lower()

        for proj in self.projects:
            score = 0
            for cat in proj.get("categories", []):
                if str(cat).lower() in field_norm or str(cat).lower() in norm_text:
                    score += 3

            for kw in proj.get("keywords", []):
                kw_l = str(kw).lower()
                if kw_l in norm_text:
                    score += 2
                if kw_l in field_norm:
                    score += 4

            scored_projects.append((score, proj))

        scored_projects.sort(key=lambda x: x[0], reverse=True)
        selected = [p for _, p in scored_projects[:3]]
        if len(selected) < 3 and len(self.projects) >= 3:
            selected = self.projects[:3]

        return selected

    def _craft_candidate_title(self, job_title: str, field: str) -> str:
        """İlan başlığına göre profesyonel alt unvan üretir."""
        title_lower = job_title.lower()
        if any(k in title_lower for k in ["game", "unity", "unreal", "oyun"]):
            return "Game Developer & Simulation Systems Engineer"
        elif any(k in title_lower for k in ["automation", "ai", "machine learning", "otomasyon", "python", "scraping"]):
            return "Software Engineer (Automation, AI & Systems)"
        elif any(k in title_lower for k in ["backend", "java", "c#", ".net", "spring", "server"]):
            return "Software Engineer (Backend, Distributed & Media Systems)"
        else:
            return "Software Engineer (Fullstack, Desktop & Systems)"

    def _render_cv_html(
        self,
        headline_title: str,
        projects: List[Dict[str, Any]],
        proficient_skills: List[str],
        intermediate_skills: List[str],
        field: str
    ) -> str:
        """A4 tek sayfa ATS uyumlu HTML şablonu oluşturur (tüm dinamik alanlar HTML-escaped)."""
        esc = lambda v: html.escape(str(v or ""), quote=True)

        pinfo = self.profile.get("personal_info", {})
        full_name = esc(pinfo.get("full_name", "Candidate"))
        city = esc(pinfo.get("city", ""))
        country = esc(pinfo.get("country", ""))
        location_line = ", ".join(x for x in (city, country) if x)
        phone = esc(pinfo.get("phone", ""))
        email_raw = str(pinfo.get("email", "") or "").strip()
        email_esc = esc(email_raw)
        linkedin_raw = str(pinfo.get("linkedin", "") or "").strip()
        github_raw = str(pinfo.get("github", "") or "").strip()

        contact_parts = []
        if location_line:
            contact_parts.append(location_line)
        if phone:
            contact_parts.append(phone)
        if email_raw:
            mail_href = _safe_href(f"mailto:{email_raw}")
            contact_parts.append(f'<a href="{mail_href}">{email_esc}</a>' if mail_href else email_esc)
        if linkedin_raw:
            li_href = _safe_href(linkedin_raw)
            li_label = esc(linkedin_raw.replace("https://", "").replace("http://", "").rstrip("/"))
            if li_href:
                contact_parts.append(f'<a href="{li_href}">{li_label}</a>')
        if github_raw:
            gh_href = _safe_href(github_raw)
            gh_label = esc(github_raw.replace("https://", "").replace("http://", "").rstrip("/"))
            if gh_href:
                contact_parts.append(f'<a href="{gh_href}">{gh_label}</a>')
        contact_bar_html = " <span>•</span> ".join(contact_parts)

        # Coursework uyarlaması
        coursework_default = "Data Structures & Algorithms, Object-Oriented Software Engineering, Operating Systems, Computer Networks"
        if "ai" in field.lower() or "otomasyon" in field.lower():
            coursework_default = "Computer Vision, Machine Learning, Data Structures & Algorithms, Operating Systems, Distributed Systems"
        elif "game" in field.lower() or "oyun" in field.lower():
            coursework_default = "Object-Oriented Programming, Computer Graphics, Physics Simulation, Data Structures, Operating Systems"

        # Eğitim HTML
        edu_entries = self.profile.get("education", [])
        edu_html_list = []
        for ed in edu_entries:
            if not isinstance(ed, dict):
                continue
            cw = esc(ed.get("coursework_default", coursework_default))
            if "ai" in field.lower() or "otomasyon" in field.lower() or "game" in field.lower() or "oyun" in field.lower():
                cw = esc(coursework_default)
            edu_html_list.append(f"""  <div class="entry">
    <div class="entry-header">
      <span class="entry-title">{esc(ed.get('institution', ''))}</span>
      <span class="entry-date">{esc(ed.get('dates', ''))}</span>
    </div>
    <div class="entry-subtitle">
      <span>{esc(ed.get('degree', ''))}</span>
      <span>{esc(ed.get('location', ''))}</span>
    </div>
    <div style="font-size: 8.7pt; color: #4b5563; margin-top: 1px;">
      <em>Coursework:</em> {cw}
    </div>
  </div>""")
        education_section = (
            f'<section>\n  <h2>Education</h2>\n' + "\n".join(edu_html_list) + "\n</section>"
            if edu_html_list else ""
        )

        # İş Deneyimi HTML
        exp_entries = self.profile.get("work_experience", [])
        exp_html_list = []
        for ex in exp_entries:
            if not isinstance(ex, dict):
                continue
            bullets_html = "\n".join(f"      <li>{esc(b)}</li>" for b in ex.get("bullets", []))
            exp_html_list.append(f"""  <div class="entry">
    <div class="entry-header">
      <span class="entry-title">{esc(ex.get('company', ''))}</span>
      <span class="entry-date">{esc(ex.get('dates', ''))}</span>
    </div>
    <div class="entry-subtitle">
      <span>{esc(ex.get('role', ''))}</span>
      <span>{esc(ex.get('location', ''))}</span>
    </div>
    <ul>
{bullets_html}
    </ul>
  </div>""")
        experience_section = (
            f'<section>\n  <h2>Work Experience</h2>\n' + "\n".join(exp_html_list) + "\n</section>"
            if exp_html_list else ""
        )

        # Projeler HTML
        projects_html_list = []
        for p in projects:
            bullets_html = "\n".join(f"      <li>{esc(b)}</li>" for b in p.get("bullets", []))
            raw_link = str(p.get("link", "") or "").strip()
            safe_link = _safe_href(raw_link)
            link_label = esc(raw_link.replace("https://", "").replace("http://", ""))
            link_html = f'<a href="{safe_link}">{link_label}</a>' if safe_link else ""
            p_html = f"""  <div class="entry">
    <div class="entry-header">
      <span class="entry-title">{esc(p.get('title', ''))}</span>
      <span class="entry-date">{link_html}</span>
    </div>
    <div class="project-tech">{esc(p.get('tech', ''))}</div>
    <ul>
{bullets_html}
    </ul>
  </div>"""
            projects_html_list.append(p_html)
        projects_html = "\n\n".join(projects_html_list)
        projects_section = (
            f'<section>\n  <h2>Key Engineering Projects</h2>\n{projects_html}\n</section>'
            if projects_html_list else ""
        )

        # Yetkinlikler HTML
        proficient_str = esc(", ".join(proficient_skills[:14]))
        tech_skills_html = f"<p><strong>Core Competencies (Proficient / Advanced):</strong> {proficient_str}</p>"

        if intermediate_skills:
            intermediate_str = esc(", ".join(intermediate_skills[:8]))
            tech_skills_html += f"\n    <p><strong>Applied Technologies (Working Knowledge / Practical):</strong> {intermediate_str}</p>"

        tech_skills_html += """
    <p><strong>Systems, Tools &amp; Infrastructure:</strong> Linux (Ubuntu/WSL2), Docker, Git/GitHub, PostgreSQL, SQLite, Playwright, REST APIs, CI/CD</p>
    <p><strong>Architecture &amp; Engineering:</strong> Clean Code, OOP, SOLID Principles, Design Patterns (Strategy, Facade), Multi-threading, Unit Testing</p>"""

        headline_esc = esc(headline_title)

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>{full_name} - {headline_esc}</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 8mm 13mm 8mm 13mm;
  }}
  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    color: #111827;
    background-color: #ffffff;
    font-size: 9.15pt;
    line-height: 1.32;
    -webkit-font-smoothing: antialiased;
  }}
  header {{
    text-align: center;
    margin-bottom: 7px;
  }}
  h1 {{
    font-size: 19pt;
    font-weight: 800;
    letter-spacing: 0.3px;
    color: #030712;
    margin-bottom: 2px;
    text-transform: uppercase;
  }}
  .subtitle {{
    font-size: 10.2pt;
    font-weight: 700;
    color: #374151;
    margin-bottom: 4px;
  }}
  .contact-bar {{
    font-size: 8.8pt;
    color: #4b5563;
  }}
  .contact-bar a {{
    color: #0f4c81;
    text-decoration: none;
    font-weight: 500;
  }}
  .contact-bar a:hover {{
    text-decoration: underline;
  }}
  .contact-bar span {{
    margin: 0 4px;
    color: #9ca3af;
  }}
  section {{
    margin-top: 6.5px;
  }}
  h2 {{
    font-size: 10.2pt;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: #111827;
    border-bottom: 1.2px solid #111827;
    padding-bottom: 1px;
    margin-bottom: 4px;
  }}
  .entry {{
    margin-bottom: 4.5px;
  }}
  .entry:last-child {{
    margin-bottom: 0;
  }}
  .entry-header {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    font-size: 9.25pt;
  }}
  .entry-title {{
    font-weight: 700;
    color: #111827;
  }}
  .entry-title a {{
    color: #0f4c81;
    text-decoration: none;
  }}
  .entry-title a:hover {{
    text-decoration: underline;
  }}
  .entry-date {{
    font-size: 8.75pt;
    color: #4b5563;
    font-style: italic;
    white-space: nowrap;
  }}
  .entry-subtitle {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    font-size: 8.85pt;
    color: #374151;
    margin-bottom: 2px;
  }}
  .entry-subtitle em {{
    font-style: italic;
  }}
  .project-tech {{
    font-size: 8.65pt;
    color: #4b5563;
    font-style: italic;
  }}
  ul {{
    margin: 2px 0 2px 0;
    padding-left: 15px;
  }}
  li {{
    margin-bottom: 1.8px;
    font-size: 8.95pt;
    line-height: 1.29;
    color: #1f2937;
  }}
  li strong {{
    color: #111827;
  }}
  .skills-list {{
    font-size: 8.95pt;
    line-height: 1.34;
  }}
  .skills-list p {{
    margin-bottom: 2px;
  }}
  .skills-list strong {{
    color: #111827;
    font-weight: 700;
  }}
</style>
</head>
<body>
<header>
  <h1>{full_name}</h1>
  <div class="subtitle">{headline_esc}</div>
  <div class="contact-bar">
    {contact_bar_html}
  </div>
</header>

{education_section}

{experience_section}

{projects_section}

<section>
  <h2>Technical Skills &amp; Competencies</h2>
  <div class="skills-list">
    {tech_skills_html}
  </div>
</section>
</body>
</html>
"""

    def _render_cover_letter_html(
        self,
        body_text: str,
        job_title: str,
        company: str,
        language: str = "en",
    ) -> str:
        """CV tasarımıyla uyumlu, XSS kaçışlı kurumsal tek sayfa A4 Cover Letter HTML üretir."""
        pinfo = self.profile.get("personal_info", {}) or {}
        full_name = html.escape(str(pinfo.get("full_name") or "Applicant").strip())
        city = str(pinfo.get("city") or "").strip()
        country = str(pinfo.get("country") or "").strip()
        location = ", ".join(x for x in (city, country) if x)
        email = str(pinfo.get("email") or "").strip()
        phone = str(pinfo.get("phone") or "").strip()
        linkedin = _safe_href(str(pinfo.get("linkedin") or "").strip())
        github = _safe_href(str(pinfo.get("github") or "").strip())

        contact_parts: List[str] = []
        if location:
            contact_parts.append(html.escape(location))
        if phone:
            contact_parts.append(html.escape(phone))
        if email:
            contact_parts.append(html.escape(email))
        if linkedin:
            contact_parts.append(f'<a href="{html.escape(linkedin, quote=True)}">LinkedIn</a>')
        if github:
            contact_parts.append(f'<a href="{html.escape(github, quote=True)}">GitHub</a>')
        contact_bar_html = " &nbsp;|&nbsp; ".join(contact_parts)

        today_str = datetime.now().strftime("%d.%m.%Y" if language == "tr" else "%B %d, %Y")
        safe_title = html.escape(str(job_title or "").strip())
        safe_company = html.escape(str(company or "").strip())
        re_label = "Başvuru:" if language == "tr" else "Re:"
        subject_line = f"{re_label} {safe_title}" + (f" — {safe_company}" if safe_company else "")

        raw_body = (body_text or "").strip()
        blocks = [b.strip() for b in re.split(r"\n\s*\n", raw_body) if b.strip()]
        if len(blocks) <= 1 and "\n" in raw_body:
            blocks = [ln.strip() for ln in raw_body.splitlines() if ln.strip()]

        paragraphs_html = "\n".join(
            f"<p>{html.escape(blk).replace(chr(10), '<br/>')}</p>" for blk in blocks
        )

        # Metinde zaten imza/isim yoksa kapanış imzası ekle
        raw_name = str(pinfo.get("full_name") or "").strip()
        tail_norm = normalize_tr(blocks[-1]) if blocks else ""
        has_signoff = bool(raw_name and normalize_tr(raw_name) in tail_norm)
        signoff_html = ""
        if not has_signoff and raw_name:
            closing = "Saygılarımla," if language == "tr" else "Sincerely,"
            signoff_html = f'<div class="signoff"><p>{closing}</p><p class="sig-name">{full_name}</p></div>'

        return f"""<!DOCTYPE html>
<html lang="{html.escape(language)}">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A4; margin: 18mm 20mm; }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
    color: #1f2937;
    font-size: 10.5pt;
    line-height: 1.55;
    margin: 0;
  }}
  header {{
    border-bottom: 2px solid #1e3a5f;
    padding-bottom: 10px;
    margin-bottom: 22px;
  }}
  h1 {{
    margin: 0 0 4px 0;
    font-size: 20pt;
    color: #111827;
    letter-spacing: -0.02em;
  }}
  .contact-bar {{
    font-size: 9pt;
    color: #4b5563;
  }}
  .contact-bar a {{
    color: #1e3a5f;
    text-decoration: none;
  }}
  .meta {{
    margin-bottom: 18px;
    font-size: 9.8pt;
    color: #374151;
  }}
  .meta .date {{
    margin-bottom: 6px;
    color: #6b7280;
  }}
  .meta .subject {{
    font-weight: 600;
    color: #111827;
  }}
  p {{
    margin: 0 0 12px 0;
    text-align: left;
  }}
  .signoff {{
    margin-top: 22px;
  }}
  .sig-name {{
    font-weight: 600;
    color: #111827;
    margin-top: 6px;
  }}
</style>
</head>
<body>
<header>
  <h1>{full_name}</h1>
  <div class="contact-bar">{contact_bar_html}</div>
</header>
<div class="meta">
  <div class="date">{html.escape(today_str)}</div>
  <div class="subject">{subject_line}</div>
</div>
<main>
  {paragraphs_html}
  {signoff_html}
</main>
</body>
</html>
"""

    def generate_cover_letter_pdf(
        self,
        body_text: str,
        job_title: str,
        company: str,
        output_dir: Path = TEMP_COVER_LETTER_DIR,
        language: str = "en",
        clear_existing: bool = True,
        playwright_instance=None,
    ) -> Path:
        """Cover Letter metnini ağ izolasyonlu A4 PDF olarak geçici klasöre derler."""
        resolved_dir = Path(output_dir).resolve()
        resolved_dir.mkdir(parents=True, exist_ok=True)
        if clear_existing:
            clear_temp_cover_letters(resolved_dir)

        prefix = self._candidate_prefix()
        safe_company = _sanitize_filename_segment(company, "Company", max_len=25)
        safe_role = _sanitize_filename_segment(job_title, "Role", max_len=30)
        filename = f"{prefix}_CoverLetter_{safe_company}_{safe_role}.pdf"
        output_path = (resolved_dir / filename).resolve()
        if not output_path.is_relative_to(resolved_dir):
            raise ValueError(f"Güvenlik: Geçersiz Cover Letter dosya yolu: {filename}")

        html_content = self._render_cover_letter_html(
            body_text=body_text,
            job_title=job_title,
            company=company,
            language=language,
        )
        self._compile_html_to_pdf(
            html_content,
            output_path,
            playwright_instance=playwright_instance,
        )
        return output_path

    def _compile_html_to_pdf(self, html_content: str, output_path: Path, playwright_instance=None):
        """Playwright Headless Chromium ile HTML'i ağ izolasyonlu olarak A4 PDF'e derler."""
        launch_args = ["--disable-gpu", "--disable-dev-shm-usage"]
        if os.getenv("PLAYWRIGHT_NO_SANDBOX") == "1":
            launch_args.append("--no-sandbox")

        def _render_with_pw(pw_obj):
            browser = pw_obj.chromium.launch(headless=True, args=launch_args)
            try:
                page = browser.new_page()
                # PDF derleme sırasında harici SSRF/ağ isteklerini tamamen engelle
                page.route("**/*", lambda route: route.abort())
                page.set_content(html_content, wait_until="load")
                page.pdf(
                    path=str(output_path),
                    format="A4",
                    print_background=True,
                    margin={"top": "8mm", "bottom": "8mm", "left": "13mm", "right": "13mm"}
                )
                logger.info(f"JIT PDF başarıyla derlendi: {output_path}")
            finally:
                browser.close()

        if playwright_instance is not None:
            _render_with_pw(playwright_instance)
            return

        with sync_playwright() as p:
            _render_with_pw(p)
