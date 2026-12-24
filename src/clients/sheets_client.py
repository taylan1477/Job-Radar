# sheets_client.py – Google Sheets entegrasyonu

import sys
import io
import re
import socket
import time
import gspread
from datetime import datetime
from urllib.parse import urlparse
from google.oauth2.service_account import Credentials
from gspread_formatting import format_cell_range, cellFormat, textFormat, numberFormat
from gspread.utils import rowcol_to_a1

from src.utils.config import CREDENTIALS_FILE, SPREADSHEET_ID

# Windows'ta zaman zaman zaman aşımına uğrayan IPv6 rotalarını atlamak için IPv4 tercih et
try:
    import urllib3.util.connection as _urllib3_cn
    _urllib3_cn.allowed_gai_family = lambda: socket.AF_INET
except Exception:
    pass

# Windows konsol encoding fix
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        # Fallback for older Python versions (<3.7)
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
]

# Header satiri (9 sutun – Kaynak kaldirildi, Durum index 8)
HEADER = [
    "Başlık", "Firma", "Alan", "Lokasyon", "Level",
    "Skor", "Link", "Tarih", "Durum",
]

# Domain -> Kisa isim eslesmesi
DOMAIN_LABELS = {
    "linkedin.com": "LinkedIn",
    "weworkremotely.com": "WWRemotely",
    "himalayas.app": "Himalayas",
    "kariyer.net": "Kariyer",
    "indeed.com": "Indeed",
    "glassdoor.com": "Glassdoor",
    "monster.com": "Monster",
    "dice.com": "Dice",
    "github.com": "GitHub",
    "stackoverflow.com": "StackOverflow",
    "remoteok.com": "RemoteOK",
    "wellfound.com": "Wellfound",
}

STATUS_OPTIONS = [
    "Favori",
    "Başvuruldu",
    "Reddedildi",
    "İşe Alındı",
    "Süre Bitti",
    "Ulaşılamaz",
    "Easy Apply Yok",
]


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]")


def _sanitize_cell_value(value):
    """Harici metinleri Google Sheets formül enjeksiyonuna karşı temizler."""
    if value is None:
        return ""
    text = _CONTROL_CHARS_RE.sub("", str(value))
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


def _make_hyperlink(url):
    """URL'yi dogrulayip guvenli =HYPERLINK("url"; "Label") formulune cevirir."""
    if not url or not str(url).strip():
        return ""
    url = str(url).strip()
    if url.upper().startswith("=HYPERLINK"):
        url = _extract_url(url).strip()

    if "\r" in url or "\n" in url or "\x00" in url:
        return ""

    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return ""

    label = "Link"
    url_lower = parsed.netloc.lower()
    for domain, name in DOMAIN_LABELS.items():
        if domain in url_lower:
            label = name
            break

    safe_url = url.replace('"', '%22').replace(';', '%3B')
    return f'=HYPERLINK("{safe_url}"; "{label}")'


def _extract_url(cell_value):
    """Hucre degerinden URL'yi cikarir."""
    if not cell_value:
        return ""
    cell_value = cell_value.strip()
    m = re.match(r'=HYPERLINK\("([^"]+)"[;,]', cell_value, re.IGNORECASE)
    if m:
        return m.group(1)
    return cell_value


def _get_sheet(retries: int = 3):
    """Google Sheet worksheet nesnesini dondurur (geçici ağ zaman aşımlarında yeniden dener)."""
    if not SPREADSHEET_ID:
        print("[HATA] SPREADSHEET_ID tanımlanmamış. Lütfen .env dosyasına SPREADSHEET_ID ekleyin.")
        return None

    transient_tokens = ("timed out", "timeout", "connection", "temporarily", "remote end closed")
    for attempt in range(1, max(1, retries) + 1):
        try:
            creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES)
            gc = gspread.authorize(creds)
            sh = gc.open_by_key(SPREADSHEET_ID)
            worksheet = sh.sheet1

            first_row = worksheet.row_values(1)
            if not first_row:
                worksheet.append_row(HEADER, value_input_option="USER_ENTERED")

            return worksheet

        except Exception as e:
            is_transient = (
                isinstance(e, (TimeoutError, ConnectionError, OSError))
                or any(tok in str(e).lower() for tok in transient_tokens)
            )
            if attempt < retries and is_transient:
                print(f"[UYARI] Google Sheets bağlantı zaman aşımı (deneme {attempt}/{retries}), tekrar deneniyor...")
                time.sleep(attempt)
                continue
            print(f"[HATA] Google Sheets baglanti hatasi: {e}")
            return None


def get_existing_entries(worksheet=None):
    """Mevcut ilanların link listesini dondurur (duplicate kontrolu icin)."""
    if worksheet is None:
        worksheet = _get_sheet()
    if not worksheet:
        return set()

    try:
        records = worksheet.get_all_values(value_render_option="FORMULA")
        if len(records) <= 1:
            return set()

        # Link kolonu (yeni index 6, eski tablolarda farkli olabilir ama fix_sheet sonrasi 6 olacak)
        # Guvenli olmak icin header kontrolu yapilabilir ama burada basite kaciyoruz
        # Simdilik 6. indekse (bazen 7 olabilir eski veride) bakalim
        
        # Header'i bul
        header = records[0]
        link_idx = -1
        for i, h in enumerate(header):
            if h.strip().lower() == "link":
                link_idx = i
                break
        
        if link_idx == -1:
            link_idx = 6  # Varsayilan

        existing_links = set()
        for row in records[1:]:
            if len(row) > link_idx and row[link_idx]:
                url = _extract_url(row[link_idx])
                if url:
                    existing_links.add(url)
        return existing_links

    except Exception as e:
        print(f"[HATA] Mevcut kayitlar okunamadi: {e}")
        return set()


def clear_sheet():
    """Sheet'teki tum verileri siler (header haric)."""
    worksheet = _get_sheet()
    if not worksheet:
        return False

    try:
        records = worksheet.get_all_values()
        if len(records) <= 1:
            print("  [INFO] Sheet zaten bos.")
            return True

        row_count = len(records)
        # Google Sheets dondurulmus (frozen) 1. satir varken tum satirlarin delete_rows ile silinmesine
        # 'Cannot delete all non-frozen rows' hatasi verir. Bu yuzden veri araligini temizliyoruz.
        worksheet.batch_clear([f"A2:I{row_count}"])
        print(f"  [OK] {row_count - 1} satir verisi temizlendi. Sheet hazirlandi.")
        return True

    except Exception as e:
        print(f"[HATA] Sheet temizleme hatasi: {e}")
        return False


def clear_unmarked_jobs():
    """Durum sütunu boş (işaretlenmemiş) ilanları siler; işaretli tüm ilanları korur."""
    worksheet = _get_sheet()
    if not worksheet:
        return False

    try:
        records = worksheet.get_all_values(value_render_option="FORMULA")
        if len(records) <= 1:
            print("  [INFO] Sheet zaten bos.")
            return True

        header = records[0]
        title_idx = -1
        company_idx = -1
        durum_idx = -1
        link_idx = -1
        score_idx = -1
        for i, h in enumerate(header):
            hl = str(h).strip().lower()
            if "başlık" in hl or "title" in hl:
                title_idx = i
            elif "firma" in hl or "company" in hl:
                company_idx = i
            elif "durum" in hl or "status" in hl:
                durum_idx = i
            elif "link" in hl:
                link_idx = i
            elif "skor" in hl or "score" in hl:
                score_idx = i

        if title_idx == -1:
            title_idx = 0
        if company_idx == -1:
            company_idx = 1
        if durum_idx == -1:
            durum_idx = 8
        if link_idx == -1:
            link_idx = 6
        if score_idx == -1:
            score_idx = 5

        kept_rows = []
        for row in records[1:]:
            has_status = len(row) > durum_idx and str(row[durum_idx]).strip() != ""
            has_identity = any(
                len(row) > idx and str(row[idx]).strip() != ""
                for idx in (title_idx, company_idx, link_idx)
            )
            if has_status and has_identity:
                kept_rows.append(row)

        total_rows = len(records) - 1
        removed_count = total_rows - len(kept_rows)

        if removed_count == 0:
            print(f"  [INFO] Silinecek işaretlenmemiş ilan bulunamadı ({len(kept_rows)} işaretli ilan korundu).")
            return True

        num_cols = max(len(HEADER), len(header))
        end_col = "".join(ch for ch in rowcol_to_a1(1, num_cols) if ch.isalpha())

        cleaned_kept_rows = []
        for row in kept_rows:
            padded = list(row[:num_cols]) + [""] * max(0, num_cols - len(row))
            cleaned_row = []
            for col_i, cell in enumerate(padded):
                if col_i == link_idx:
                    cleaned_row.append(_make_hyperlink(cell))
                elif col_i == score_idx:
                    if isinstance(cell, (int, float)):
                        cleaned_row.append(str(cell).replace(".", ","))
                    else:
                        cleaned_row.append(_sanitize_cell_value(cell))
                else:
                    cleaned_row.append(_sanitize_cell_value(cell))
            cleaned_kept_rows.append(cleaned_row)

        # Frozen 1. satırla güvenli silme: önce tüm veri aralığını temizle
        worksheet.batch_clear([f"A2:{end_col}{len(records)}"])

        if cleaned_kept_rows:
            worksheet.update(
                range_name=f"A2:{end_col}{len(cleaned_kept_rows) + 1}",
                values=cleaned_kept_rows,
                value_input_option="USER_ENTERED",
            )

        print(f"  [OK] {removed_count} işaretlenmemiş ilan silindi, {len(cleaned_kept_rows)} işaretli ilan korundu.")
        return True

    except Exception as e:
        print(f"[HATA] İşaretlenmemiş ilanları temizleme hatası: {e}")
        return False


def append_jobs(jobs):
    """İlanlari Google Sheets'e mevcut satırların sonrasına ekler. (eklenen, duplicate) tuple dondurur."""
    worksheet = _get_sheet()
    if not worksheet:
        return 0, 0

    try:
        records = worksheet.get_all_values(value_render_option="FORMULA")
    except Exception as e:
        print(f"[HATA] Mevcut kayitlar okunamadi: {e}")
        return 0, 0

    existing = set()
    if len(records) > 1:
        header = records[0]
        link_idx = -1
        for i, h in enumerate(header):
            if str(h).strip().lower() == "link":
                link_idx = i
                break
        if link_idx == -1:
            link_idx = 6
        for row in records[1:]:
            if len(row) > link_idx and row[link_idx]:
                url = _extract_url(str(row[link_idx]))
                if url:
                    existing.add(url)

    rows_to_add = []
    duplicates = 0

    for job in jobs:
        link = job.get("link", "").strip()
        if not link or link in existing:
            duplicates += 1
            continue

        existing.add(link)
        # Kaynak (source) artalana yazilmiyor
        rows_to_add.append([
            _sanitize_cell_value(job.get("title", "")),
            _sanitize_cell_value(job.get("company", "")),
            _sanitize_cell_value(job.get("field", "diğer")),
            _sanitize_cell_value(job.get("location", "")),
            _sanitize_cell_value(job.get("level", "bilinmiyor")),
            str(job.get("total_score", 0)).replace(".", ","),
            _make_hyperlink(link),
            _sanitize_cell_value(job.get("published", "")), # Tarih
            "",  # Durum (bos birakilir, dropdown kullanici sececek)
        ])

    if not rows_to_add:
        return 0, duplicates

    try:
        # values:append OVERWRITE riskini önlemek için deterministik satır aralığına yaz
        last_row = max(1, len(records))
        next_row = last_row + 1
        end_row = next_row + len(rows_to_add) - 1

        current_row_count = getattr(worksheet, "row_count", 0)
        if isinstance(current_row_count, int) and end_row > current_row_count:
            worksheet.add_rows(end_row - current_row_count)

        worksheet.update(
            range_name=f"A{next_row}:I{end_row}",
            values=rows_to_add,
            value_input_option="USER_ENTERED",
        )
        print(f"  [OK] {len(rows_to_add)} satir toplu eklendi (A{next_row}:I{end_row}).")
    except Exception as e:
        print(f"  [HATA] Toplu ekleme basarisiz: {e}")
        return 0, duplicates

    return len(rows_to_add), duplicates


def _normalize_date(val):
    if not val or not val.strip():
        return ""
    val = val.strip()

    if val.isdigit() and len(val) == 5:
        try:
            from datetime import timedelta
            dt = datetime(1899, 12, 30) + timedelta(days=int(val))
            return dt.strftime("%Y-%m-%d")
        except:
            pass

    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(val)
        return dt.strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        pass

    date_only = re.split(r'[T ]', val)[0].strip()
    if re.match(r'^\d{4}-\d{2}-\d{2}$', date_only):
        return date_only

    for fmt in ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y"]:
        try:
            return datetime.strptime(date_only, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
            
    try:
        return datetime.fromisoformat(val).strftime("%Y-%m-%d")
    except:
        pass

    return date_only if date_only != val else val


def format_columns(worksheet, num_rows):
    """Sutunlara display formati ve validation uygular."""
    if num_rows < 2:
        return

    try:
        # H (Tarih) kolonunu (index 7, 1-based index 8) Date formatina zorla
        # A1 notasyonunda H2:H{num_rows}
        date_range = f"H2:H{num_rows}"
        format_cell_range(worksheet, date_range, cellFormat(
            numberFormat=numberFormat(type='DATE', pattern='yyyy-mm-dd')
        ))
        print("  [INFO] Tarih kolonu (H) formatlandi: yyyy-mm-dd")

        # F (Skor) kolonunu (index 5, 1-based index 6) Number formatina zorla
        score_range = f"F2:F{num_rows}"
        format_cell_range(worksheet, score_range, cellFormat(
            numberFormat=numberFormat(type='NUMBER', pattern='#,##0.0')
        ))
        
        # Validation for Status (I column, index 8)
        set_status_validation(worksheet, num_rows)
        
        # Row coloring based on Status (Conditional Formatting)
        apply_conditional_formatting(worksheet, num_rows)
        
    except Exception as e:
        print(f"  [UYARI] Formatlama hatasi: {e}")


def apply_conditional_formatting(worksheet, num_rows):
    """Satirlari durum degerine gore renklendirir."""
    if num_rows < 2:
        return

    try:
        # Renk Tanimlari (RGB 0.0 - 1.0)
        # Daha profesyonel, göz yormayan pastel tonlar
        # Soft Rose / Muted Red: Daha açık ama doymuş bir ton.
        # Okunabilirliği artırır, "alarm" gibi parlamaz.
        color_red = {"red": 0.35, "green": 0.15, "blue": 0.15}
        # Sage Green: Griye yakın, çok yumuşak bir yeşil.
        # Uzun süre bakıldığında gözü en az yoran tondur.
        color_pale_green = {"red": 0.22, "green": 0.32, "blue": 0.25}
        # Muted Amber: Turuncuya kaçmayan, saman rengi bir sarı.
        color_yellow = {"red": 0.35, "green": 0.30, "blue": 0.15}

        # Emerald Forest: Biraz daha derinliği olan, güven veren bir yeşil.
        color_bright_green = {"red": 0.12, "green": 0.28, "blue": 0.20}
        # Slate Blue: Easy Apply olmayan ilanlar için nötr/koyu gri-mavi ton.
        color_slate = {"red": 0.25, "green": 0.27, "blue": 0.32}
        # Durum Gecerlilik Listesi (Spelling kontrolu)
        # Red: "Reddedildi", "Ulaşılamaz", "Süre Bitti"
        # Pale Green: "Başvuruldu"
        # Yellow: "Favori"
        # Bright Green: "İşe Alındı"

        requests = []
        
        # Onceki kurallari temizle (Batch update ile her seferinde sifirdan eklemek yerine)
        # Gspread-formatting'in boyle bir yetenegi var mi bakilmali ama manuel batchUpdate daha kesin.
        
        # Kosullu bicimlendirmeleri silmek icin (ilgili sheet'teki tum kurallari sil)
        # Bu biraz karmasik (index bilmek lazim). 
        # Simdilik sadece ekleyelim, cok birikirse temizlik gerekir.

        def add_single_rule(status, color):
            # En basit kural: =$I2="Durum"
            # Locale bagimliligi ihtimaline karsi en sade hali
            formula = f'=$I2="{status}"'
            return {
                "addConditionalFormatRule": {
                    "rule": {
                        "ranges": [{
                            "sheetId": worksheet.id,
                            "startRowIndex": 1,
                            "endRowIndex": num_rows,
                            "startColumnIndex": 0,
                            "endColumnIndex": 9
                        }],
                        "booleanRule": {
                            "condition": {
                                "type": "CUSTOM_FORMULA",
                                "values": [{"userEnteredValue": formula}]
                            },
                            "format": {
                                "backgroundColor": color
                            }
                        }
                    },
                    "index": 0
                }
            }

        # Kurallari sirayla ekle (Index: 0 her seferinde en uste ekler)
        # Kirmizi Grup
        for s in ["Reddedildi", "Ulaşılamaz", "Süre Bitti"]:
            requests.append(add_single_rule(s, color_red))

        # Easy Apply Yok
        requests.append(add_single_rule("Easy Apply Yok", color_slate))
        
        # Basvuruldu
        requests.append(add_single_rule("Başvuruldu", color_pale_green))
        
        # Favori
        requests.append(add_single_rule("Favori", color_yellow))
        
        # Yesil Grup
        for s in ["İşe Alındı"]:
            requests.append(add_single_rule(s, color_bright_green))

        worksheet.spreadsheet.batch_update({"requests": requests})
        print(f"  [INFO] Satir renklendirme kurallari (Individual Rules) uygulandi.")

    except Exception as e:
        print(f"  [UYARI] Renklendirme hatasi: {e}")


def set_status_validation(worksheet, num_rows):
    """Durum kolonuna (I) Smart Chip dropdown validation ekler."""
    if num_rows < 2:
        return
        
    try:
        # I kolonu (Index 8) -> Durum
        start_row = 1  # 0-indexed, skip header (row 0) -> row 1 is data start
        end_row = num_rows # non-inclusive or inclusive? API usually non-inclusive for end index? No, it's endRowIndex.
        
        # Google Sheets API v4 DataValidation
        # Durum kolonuna Dropdown (Smart Chip stili)
        
        requests = [{
            "setDataValidation": {
                "range": {
                    "sheetId": worksheet.id,
                    "startRowIndex": 1,
                    "endRowIndex": num_rows,
                    "startColumnIndex": 8,
                    "endColumnIndex": 9
                },
                "rule": {
                    "condition": {
                        "type": "ONE_OF_LIST",
                        "values": [{"userEnteredValue": v} for v in STATUS_OPTIONS]
                    },
                    "showCustomUi": True, # Dropdown goster
                    "strict": True
                }
            }
        }]
        
        worksheet.spreadsheet.batch_update({"requests": requests})
        print(f"  [INFO] Durum kolonuna (I) Dropdown validation eklendi.")
        
    except Exception as e:
        print(f"  [UYARI] Validation ekleme hatasi: {e}")


def fix_sheet():
    """
    Mevcut Sheet tablosunu duzeltir:
    1. 'Kaynak' sutununu kaldirir (veya gormezden gelir).
    2. Yeni header yapisina (9 sutun) cevirir.
    3. Tarih ve Skor formatlarini duzeltir.
    4. Linkleri duzeltir.
    5. Durum sutununu korur ve Dropdown ekler.
    """
    from src.core.scorer import detect_field, detect_location, detect_level, calculate_score

    worksheet = _get_sheet()
    if not worksheet:
        return False

    try:
        raw_data = worksheet.get_all_values(value_render_option="FORMULA")
        if not raw_data:
            print("  [INFO] Sheet bos.")
            return True

        # FORMULA modu sayilari float yapabilir, str'ye cevir
        all_data = [[str(cell) if not isinstance(cell, str) else cell for cell in row] for row in raw_data]

        print(f"  [INFO] Okunan veri: {len(all_data)} satir, {len(all_data[0])} sutun.")

        # --- Eski kolonlari tespit et ---
        old_header = all_data[0]
        # Kolon mapping
        # Beklenen: Baslik, Firma, Alan, Lokasyon, Level, Skor, Link, [Kaynak], Tarih, Durum
        
        col_map = {
            "Baslik": -1, "Firma": -1, "Alan": -1, "Lokasyon": -1, "Level": -1,
            "Skor": -1, "Link": -1, "Tarih": -1, "Durum": -1
        }
        
        for i, h in enumerate(old_header):
            h_lower = h.strip().lower()
            if "başlık" in h_lower or "title" in h_lower: col_map["Baslik"] = i
            elif "firma" in h_lower or "company" in h_lower: col_map["Firma"] = i
            elif "alan" in h_lower or "field" in h_lower: col_map["Alan"] = i
            elif "lokasyon" in h_lower or "location" in h_lower: col_map["Lokasyon"] = i
            elif "level" in h_lower: col_map["Level"] = i
            elif "skor" in h_lower or "score" in h_lower: col_map["Skor"] = i
            elif "link" in h_lower: col_map["Link"] = i
            elif "tarih" in h_lower or "date" in h_lower: col_map["Tarih"] = i
            elif "durum" in h_lower or "status" in h_lower: col_map["Durum"] = i

        # Eger Link bulunamadiysa varsayilan 6
        if col_map["Link"] == -1: col_map["Link"] = 6
        
        # --- Durum haritasi (Link -> Durum, Title+Company -> Durum) ---
        durum_map = {}
        tc_map = {}
        durum_idx = col_map["Durum"]
        link_idx = col_map["Link"]
        title_idx = col_map["Baslik"]
        comp_idx = col_map["Firma"]
        
        if durum_idx != -1:
            for row in all_data[1:]:
                if len(row) > durum_idx:
                    durum_val = row[durum_idx].strip()
                    if durum_val:
                        # 1. URL Map
                        if link_idx != -1 and len(row) > link_idx:
                            url = _extract_url(row[link_idx])
                            if url:
                                durum_map[url] = durum_val
                                # Clean URL map (query params ignore)
                                base_url = url.split("?")[0]
                                durum_map[base_url] = durum_val
                                
                        # 2. Title + Company Map
                        if title_idx != -1 and comp_idx != -1 and len(row) > max(title_idx, comp_idx):
                            t = row[title_idx].strip().lower()
                            c = row[comp_idx].strip().lower()
                            if t:
                                tc_map[f"{t}|{c}"] = durum_val
                        
        print(f"  [INFO] {len(durum_map)} durum kaydı hafızaya alındı.")

        # --- YENI veriyi olustur ---
        new_data = [HEADER]
        
        for i, row in enumerate(all_data[1:]):
            # Eski row'dan verileri cek
            def get_val(key, default=""):
                idx = col_map.get(key, -1)
                if idx != -1 and idx < len(row):
                    return row[idx]
                # Fallback: eger map yoksa indeksle dene (riskli ama bos donmekten iyidir)
                # Yeni siraya gore degil eski siraya gore tahmin:
                # 0:Title, 1:Comp, 2:Field, 3:Loc, 4:Lvl, 5:Score, 6:Link, 7:Source, 8:Date, 9:Status
                fallback_idxs = {
                    "Baslik": 0, "Firma": 1, "Alan": 2, "Lokasyon": 3, "Level": 4, 
                    "Skor": 5, "Link": 6, "Tarih": 8
                }
                fb_idx = fallback_idxs.get(key, -1)
                if fb_idx != -1 and fb_idx < len(row):
                    return row[fb_idx]
                return default

            title = get_val("Baslik")
            company = get_val("Firma")
            source_val = "" # Kaynak artik yok ama skorda kullaniliyordu
            # Kaynak eski row[7] olabilir
            if len(row) > 7: source_val = row[7] 
            
            # Yeniden skorlamak icin metin (Kaynak dahil degil artik veya sadece text olarak)
            # detect_field vs fonksiyonlari text bazli
            full_text = f"{title} {company} {get_val('Lokasyon')} {get_val('Alan')} {source_val}"
            
            new_field = detect_field(full_text)
            new_location = detect_location(full_text)
            new_level = detect_level(full_text)
            
            link_raw = get_val("Link")
            url = _extract_url(link_raw)
            
            detected_source = "linkedin" if (url and "linkedin" in url.lower()) else ""
            new_score = calculate_score(new_field, new_location, new_level, source=detected_source)
            
            new_link = _make_hyperlink(url)
            
            # Tarih
            raw_date = get_val("Tarih")
            new_date = _normalize_date(raw_date)
            
            # Durum kurtarma
            status = ""
            base_url = url.split("?")[0] if url else ""
            tc_key = f"{title.strip().lower()}|{company.strip().lower()}"
            
            if url in durum_map:
                status = durum_map[url]
            elif base_url and base_url in durum_map:
                status = durum_map[base_url]
            elif tc_key in tc_map:
                status = tc_map[tc_key]
            
            new_row = [
                _sanitize_cell_value(title),
                _sanitize_cell_value(company),
                _sanitize_cell_value(new_field),
                _sanitize_cell_value(new_location),
                _sanitize_cell_value(new_level),
                str(new_score).replace(".", ","),
                new_link,
                _sanitize_cell_value(new_date),
                _sanitize_cell_value(status)
            ]
            new_data.append(new_row)

        print(f"  [INFO] Yeni tablo hazirlandi: {len(new_data)} satir.")

        # --- Sheet'i temizle ve yaz ---
        worksheet.clear()
        
        # 9 sutun (I)
        last_col = "I"
        worksheet.update(
            range_name=f"A1:{last_col}{len(new_data)}",
            values=new_data,
            value_input_option="USER_ENTERED",
        )

        # Fazla sutunlari sil
        if worksheet.col_count > 9:
            worksheet.delete_columns(10, worksheet.col_count)

        # Format ve Validation
        format_columns(worksheet, len(new_data))
        
        print(f"  [OK] Tablo guncellendi (Kaynak silindi, Durum validasyonu eklendi).")
        return True

    except Exception as e:
        print(f"[HATA] Tablo duzeltme hatasi: {e}")
        import traceback
        traceback.print_exc()
        return False


def get_eligible_jobs_for_application(
    min_score: float = 2.5,
    max_score: float = 10.0,
    include_easy_apply_yok: bool = False,
):
    """
    Başvuru yapılmaya uygun ilanları Google Sheets'ten çeker:
    - Durum sütunu boş veya henüz başvurulmamış olanlar
    - Skor >= min_score olanlar
    - include_easy_apply_yok=True ise 'Easy Apply Yok' ilanlarını da dahil eder (harici başvuru modu).
    """
    worksheet = _get_sheet()
    if not worksheet:
        return []

    try:
        rows = worksheet.get_all_values(value_render_option="FORMULA")
        if len(rows) <= 1:
            return []

        eligible_jobs = []
        already_applied_statuses = {"başvuruldu", "mülakat", "görüşmede", "işe alındı", "reddedildi", "süre bitti", "ulaşılamaz", "easy apply yok"}
        if include_easy_apply_yok:
            already_applied_statuses.discard("easy apply yok")

        for i, row in enumerate(rows[1:], start=2):
            if len(row) < 7:
                continue

            title = str(row[0]).strip() if len(row) > 0 and row[0] is not None else ""
            company = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
            field = str(row[2]).strip() if len(row) > 2 and row[2] is not None else ""
            location = str(row[3]).strip() if len(row) > 3 and row[3] is not None else ""
            level = str(row[4]).strip() if len(row) > 4 and row[4] is not None else ""
            
            raw_score = row[5] if len(row) > 5 else 0
            if isinstance(raw_score, (int, float)):
                score = float(raw_score)
            else:
                try:
                    score = float(str(raw_score).strip().replace(",", "."))
                except (ValueError, TypeError):
                    score = 0.0

            raw_link = str(row[6]).strip() if len(row) > 6 and row[6] is not None else ""
            link = _extract_url(raw_link)
            status = str(row[8]).strip() if len(row) > 8 and row[8] is not None else ""

            # Henüz başvurulmamış ve skoru eşik üstü olanlar
            if status.lower() not in already_applied_statuses and (min_score <= score <= max_score):
                eligible_jobs.append({
                    "row_idx": i,
                    "title": title,
                    "company": company,
                    "field": field,
                    "location": location,
                    "level": level,
                    "score": score,
                    "link": link,
                    "status": status
                })

        return eligible_jobs

    except Exception as e:
        print(f"[HATA] Başvuruya uygun ilanlar okunamadı: {e}")
        return []


def update_job_status(row_idx: int, status: str, worksheet=None) -> bool:
    """Belirtilen satırdaki ilanın 'Durum' (I sütunu) hücresini günceller."""
    if not isinstance(row_idx, int) or isinstance(row_idx, bool) or row_idx < 2:
        print(f"[HATA] Geçersiz satır indeksi: {row_idx}")
        return False
    if status not in STATUS_OPTIONS:
        print(f"[HATA] İzin verilmeyen Durum değeri reddedildi: {status!r}")
        return False

    if worksheet is None:
        worksheet = _get_sheet()
    if not worksheet:
        return False

    cell_a1 = f"I{row_idx}"
    transient_tokens = ("429", "quota", "timed out", "timeout", "connection", "temporarily", "remote end closed")
    for attempt in range(1, 4):
        try:
            worksheet.update(
                range_name=cell_a1,
                values=[[status]],
                value_input_option="USER_ENTERED",
            )
            return True
        except Exception as e:
            err_msg = str(e).lower()
            if "data validation" in err_msg or "violates" in err_msg:
                try:
                    raw_row_count = getattr(worksheet, "row_count", row_idx)
                    num_rows = max(row_idx, raw_row_count if isinstance(raw_row_count, int) else row_idx)
                    set_status_validation(worksheet, num_rows)
                    worksheet.update(
                        range_name=cell_a1,
                        values=[[status]],
                        value_input_option="USER_ENTERED",
                    )
                    return True
                except Exception as retry_err:
                    print(f"[HATA] Durum güncellenemedi (Satır {row_idx}, retry): {retry_err}")
                    return False
            is_transient = (
                isinstance(e, (TimeoutError, ConnectionError, OSError))
                or any(tok in err_msg for tok in transient_tokens)
            )
            if attempt < 3 and is_transient:
                print(f"[UYARI] Durum yazma geçici hatası (Satır {row_idx}, deneme {attempt}/3), tekrar deneniyor...")
                time.sleep(2 * attempt)
                continue
            print(f"[HATA] Durum güncellenemedi (Satır {row_idx}): {e}")
            return False
    return False


def get_applied_jobs():
    """Daha önce başvurulmuş veya süreçte olan ilanları (şirket ve satır indeksiyle) döndürür."""
    worksheet = _get_sheet()
    if not worksheet:
        return []

    try:
        rows = worksheet.get_all_values(value_render_option="FORMULA")
        if len(rows) <= 1:
            return []

        active_jobs = []
        for i, row in enumerate(rows[1:], start=2):
            if len(row) < 9:
                continue
            title = str(row[0]).strip() if len(row) > 0 and row[0] is not None else ""
            company = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
            status = str(row[8]).strip() if len(row) > 8 and row[8] is not None else ""

            applied_statuses = {"başvuruldu", "mülakat", "görüşmede", "reddedildi", "işe alındı"}
            if status.lower() in applied_statuses:
                active_jobs.append({
                    "row_idx": i,
                    "title": title,
                    "company": company,
                    "status": status
                })

        return active_jobs
    except Exception as e:
        print(f"[HATA] Başvurulmuş ilanlar okunamadı: {e}")
        return []
