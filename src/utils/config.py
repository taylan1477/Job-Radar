# config.py – Job Radar Konfigurasyon v0.5 (rules.yaml Loader & Fallback)

import os
from pathlib import Path
import yaml
from dotenv import load_dotenv

load_dotenv()

# ──────────────────────────────────────────────
# Google Sheets Ayarlari
# ──────────────────────────────────────────────
CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID", "")
SPREADSHEET_NAME = "Job Radar"
WORKSHEET_NAME = "İlanlar"

# ──────────────────────────────────────────────
# JSearch API Key (yalnızca .env / ortam değişkeninden okunur)
# ──────────────────────────────────────────────
JSEARCH_API_KEY = os.getenv("JSEARCH_API_KEY", "")

# ──────────────────────────────────────────────
# rules.yaml Dosyasini Yukle
# ──────────────────────────────────────────────
RULES_PATH = Path("rules.yaml")

def load_rules(file_path: Path = RULES_PATH) -> dict:
    """rules.yaml dosyasini guvenli sekilde okur."""
    if file_path.exists():
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
                if isinstance(data, dict):
                    return data
        except Exception as e:
            print(f"[UYARI] rules.yaml okunamadi: {e}. Varsayilanlar kullaniliyor.")
    return {}

_rules = load_rules()

# ──────────────────────────────────────────────
# Skor Agirliklari
# ──────────────────────────────────────────────
_weights = _rules.get("weights", {})
FIELD_WEIGHT = float(_weights.get("field", 0.3))
LOCATION_WEIGHT = float(_weights.get("location", 0.4))
LEVEL_WEIGHT = float(_weights.get("level", 0.3))

# ──────────────────────────────────────────────
# Alan Puanlari ve Oncelik Siralamasi
# ──────────────────────────────────────────────
FIELD_SCORES = _rules.get("field_scores", {
    "gamedev": 5,
    "savunma_simülasyon": 4,
    "yazılım": 4,
    "sistem_network": 3,
    "veri_bi": 3,
    "endüstriyel_otomasyon": 3,
    "diğer": 1,
})

FIELD_PRIORITY = _rules.get("field_priority", [
    "gamedev",
    "savunma_simülasyon",
    "yazılım",
    "sistem_network",
    "veri_bi",
    "endüstriyel_otomasyon",
    "diğer"
])

# ──────────────────────────────────────────────
# Lokasyon Puanlari
# ──────────────────────────────────────────────
LOCATION_SCORES = _rules.get("location_scores", {
    "ankara": 5,
    "remote": 5,
    "hybrid_ankara": 5,
    "türkiye": 3,
    "istanbul": 3,
    "izmir": 2,
    "bursa": 2,
    "avrupa": 1,
    "abd": 0,
    "diğer": 0,
    "dead": -10,
})

# ──────────────────────────────────────────────
# Seviye Puanlari
# ──────────────────────────────────────────────
LEVEL_SCORES = _rules.get("level_scores", {
    "junior": 5,
    "entry": 5,
    "mid": 2,
    "bilinmiyor": 0,
    "senior": -10,
    "lead": -15,
})

# ──────────────────────────────────────────────
# Anahtar Kelimeler (Field, Location, Level, Negative, Relevance)
# ──────────────────────────────────────────────
FIELD_KEYWORDS = _rules.get("field_keywords", {})
LOCATION_KEYWORDS = _rules.get("location_keywords", {})
LEVEL_KEYWORDS = _rules.get("level_keywords", {})
NEGATIVE_KEYWORDS = _rules.get("negative_keywords", [])

# Kariyer.net ve harici filtreler icin relevance listesi
RELEVANCE_KEYWORDS = _rules.get("relevance_keywords", [
    "yazılım", "software", "developer", "geliştirici", "mühendis", "engineer",
    "programcı", "programmer", "kodlama", "coding", "web developer",
    "unity", "unreal", "game dev", "oyun geliştir", "gameplay", "game designer",
    "simülasyon", "simulation", "sistem entegrasyon", "system integration",
    "ara katman", "middleware", "sistem yöneticisi", "system administrator", "sysadmin",
    "noc", "network", "ağ mühendisi", "it operasyon", "sre", "devops", "cloud",
    "veritabanı", "database", "dba", "sql", "iş zekası", "business intelligence",
    "bi developer", "etl", "veri madenciliği", "data mining", "scraping",
    "data engineer", "veri mühendisi", "data analyst", "erp", "sap", "otomasyon",
    "automation", "scada", "plc", "rpa", "wms", "ürün mühendisi", "streaming",
    "uygulama destek", "application support", "sdet", "test engineer", "qa engineer"
])

# Genel teknik tespit icin yedek liste
SOFTWARE_KEYWORDS = [
    "developer", "engineer", "programmer", "geliştirici", "mühendis",
    "programcı", "coding", "development", "yazılım", "software",
    "bilişim", "it", "teknik", "analist", "uzman"
]

# ──────────────────────────────────────────────
# Platform Bazli Arama Sorgulari
# ──────────────────────────────────────────────
_searches = _rules.get("searches", {})
LINKEDIN_SEARCHES = _searches.get("linkedin", [])
JSEARCH_QUERIES = _searches.get("jsearch", [])
KARIYER_SEARCHES = _searches.get("kariyer", [])

# ──────────────────────────────────────────────
# Tam Otonom Başvuru & Gmail Konfigürasyonu
# ──────────────────────────────────────────────
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GMAIL_USER = os.getenv("GMAIL_USER", "")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "")

# CV Dosya Yolu (ortam değişkeni veya kök dizindeki cv.pdf)
CV_PATH = Path(os.getenv("CV_PATH", "cv.pdf"))

# Başvuru Güvenlik ve Skor Limitleri
MIN_APPLICATION_SCORE = float(os.getenv("MIN_APPLICATION_SCORE", "3.3"))
MAX_APPLICATION_SCORE = float(os.getenv("MAX_APPLICATION_SCORE", "4.3"))
MAX_APPLICATIONS_PER_RUN = int(os.getenv("MAX_APPLICATIONS_PER_RUN", "15"))
DAILY_EASY_APPLY_LIMIT = max(1, int(os.getenv("DAILY_EASY_APPLY_LIMIT", "35")))
DAILY_EASY_APPLY_RESET_HOUR = int(os.getenv("DAILY_EASY_APPLY_RESET_HOUR", "11")) % 24
EASY_APPLY_HISTORY_PATH = Path(os.getenv("EASY_APPLY_HISTORY_PATH", "easy_apply_history.json"))
TEMP_COVER_LETTER_DIR = Path(
    os.getenv("TEMP_COVER_LETTER_DIR", "cv_suite/temp_cover_letters")
)
CONFIRM_TIMEOUT_SECONDS = int(os.getenv("CONFIRM_TIMEOUT_SECONDS", "5"))
_delay_min = max(0, int(os.getenv("APPLICATION_DELAY_MIN", "5")))
_delay_max = max(_delay_min, int(os.getenv("APPLICATION_DELAY_MAX", "10")))
APPLICATION_DELAY_RANGE = (_delay_min, _delay_max)  # Human-like saniye aralığı

