# 🎯 Job Radar v1.0 — Otonom İş Arama, Başvuru ve Takip Sistemi

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Playwright](https://img.shields.io/badge/Playwright-Automation-45ba4b?logo=playwright&logoColor=white)](https://playwright.dev/)
[![Gemini AI](https://img.shields.io/badge/Gemini%20AI-3.5%20Flash--Lite-8E75C2?logo=google&logoColor=white)](https://ai.google.dev/)
[![Tests](https://img.shields.io/badge/Tests-99%20Passed-success)](tests/)
[![Status](https://img.shields.io/badge/Status-Active-brightgreen)](https://github.com/taylan1477/Job-Radar)
[![License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)
[![Clean Code](https://img.shields.io/badge/Clean%20Code-SOLID%20Standards-blueviolet)](src/core/scoring_service.py)

**Job Radar**, yazılım ve GameDev odaklı iş ilanlarını çoklu kaynaklardan otomatik olarak toplayan, NLP ve kural tabanlı algoritmalarla skorlayan, Google Sheets üzerinde canlı bir dashboard sunan ve **LinkedIn Easy Apply** ile **İK E-posta kanalları** üzerinden uçtan uca **otonom başvuru ve sonuç takibi** gerçekleştiren yeni nesil bir kariyer otomasyon pipeline'ıdır.

> [!IMPORTANT]
> Bu proje; yalnızca bir veri madenciliği aracı değil, aynı zamanda **Playwright tabanlı Web Otomasyonu**, **Gemini LLM Entegrasyonu**, **SOLID Prensipleri**, **Clean Code** ve **Savunmacı Mühendislik (Defensive Engineering)** standartlarını sergileyen kapsamlı bir sistemdir.

---

## 🚀 Öne Çıkan Yetenekler

```
  [Veri Toplama] ───► [NLP Skorlama] ───► [Google Sheets] ───► [Otonom Başvuru] ───► [Gmail Takip]
   LinkedIn / API      TF-IDF + Regex       Smart Chips      Easy Apply / Harici ATS   IMAP + AI Analiz
```

- **Çok Kaynaklı Veri Madenciliği (Multi-Source Aggregation):**
  - **LinkedIn:** Playwright ile stealth modda dinamik web kazıma (~170+ ilan).
  - **JSearch (RapidAPI):** Global aggregator REST API entegrasyonu (~40+ ilan).
  - **RSS Feeds:** WeWorkRemotely ve Himalayas akışları (~125+ ilan).
  - **Kariyer.net:** WAF uyumlu Playwright kazıma altyapısı.
- **Hibrit Skorlama Motoru (NLP + Heuristic Scoring):**
  - Alan (GameDev, C#, Python, C++ vb.), lokasyon (Ankara, Remote, Hibrit) ve tecrübe seviyesine (Junior, Mid, Senior) göre ağırlıklı puanlama.
  - **Dil Bariyeri Kontrolü:** Türkçe ve İngilizce dışındaki ilanları anında eleyen dil tespit filtresi.
  - **Platform Önceliği:** LinkedIn ilanlarına `+1.0` bonus, harici panolara `-1.0` puan kesintisi.
- **Google Sheets Canlı Yönetim Paneli:**
  - Otomatik formül eşitleme, koşullu satır renklendirme ve açılır menülü **Smart Chips** (`Favori, Başvuruldu, Reddedildi, İşe Alındı, Süre Bitti, Ulaşılamaz, Easy Apply Yok`).
  - Windows IPv6 zaman aşımlarına karşı IPv4 öncelikli bağlantı ve geçici hata/429 yeniden deneme (retry) koruması.
- **Dinamik CV Motoru & JIT Sıcak CV Boru Hattı (Dynamic CV Engine):**
  - **`cv_preferences.mode` Destekli Karar Matrisi:**
    - `catalog`: LinkedIn'de önceden yüklenmiş 4 katalog CV'sinden (`Game_Simulation`, `Software_Systems`, `Automation_AI`, `IT_Systems_Automation`) en uygun kartı sıfır upload ile doğrudan seçer.
    - `tailored`: Adayın gerçek projelerinden en uyumlu 3'ünü seçip Playwright ile `< 0.8s` içinde ilana özel tek sayfa A4 PDF derler.
    - `hybrid`: `Skor >= 4.0` veya Harici/İK e-postalarında Mod 2 JIT PDF, standart Easy Apply ilanlarında Mod 1 katalog eşleme kullanır.
  - **Akıllı Yetkinlik Konumlandırma (Smart Skill Positioning):** Bilinen yetkinlikler *Proficient / Advanced*, ilanda aranan diğer araçlar *Intermediate / Working Knowledge* olarak konumlandırılır; abartısız ve dengeli bir sunum yapılır.
- **Otonom Çift Kanallı Başvuru Motoru (Auto-Apply Pipeline):**
  - **LinkedIn Easy Apply Botu:** Oturumu korunan Chromium ile kayıtlı CV kartı seçimi, React kontrollü radio/checkbox gerçek `click` + otomatik `resync` doğrulaması, adım adım ilerleme ve çözülemeyen durumlarda tarayıcıyı açık bırakan manuel müdahale duraklatması.
  - **Günlük 35 Easy Apply Kota Koruması (11:00 Sıfırlama):** Gmail IMAP onay mailleri ile yerel atomik geçmiş (`easy_apply_history.json`) birleştirilerek günlük kullanım izlenir; 35/35'e ulaşıldığında uyarı verilir ve **36. Easy Apply denenmeden** durdurulur.
  - **Easy Apply Ön Sınıflandırıcı (Menü 10):** Başvuru yapmadan tablodaki ilanları tek oturumda tarayarak `Easy Apply Yok`, `Süre Bitti` ve zaten başvurulmuş (`Başvuruldu`) ilanları önceden işaretler.
  - **Harici ATS Başvuru Motoru (`ExternalApplyClient`):** LinkedIn'deki `Easy Apply Yok` ve harici URL ilanlarını Lever, Greenhouse, Ashby, Workable ve Breezy gibi platformlarda doldurur (çok adımlı yönlendirmede *"Apply To Position"* ile LinkedIn OAuth'u atlama, asenkron CV parser sonrası `Current company` temizliği). Her ilan başında ve manuel müdahale ekranında **önerilen CV adı, tam dosya yolu ve gerekçesi** loglanır; ilan açıklaması okunduktan sonra isteğe bağlı (`E/H`) olarak `cv_suite/temp_cover_letters/` altında **tek aktif geçici Cover Letter A4 PDF** (otomatik TR/EN, formda dosya yükleme alanı varsa otomatik yükleme, `<textarea>` metnini yeniden kullanma ve oturum / `Ctrl+C` sonunda otomatik temizlik) üretilir. CAPTCHA/hCaptcha ve üyelik duvarlarında asla bypass denemez; `[MANUEL MÜDAHALE]` ile tarayıcıyı açık bırakır. Günlük **35 Easy Apply limitinden bağımsız** çalışır.
  - **Human-in-the-Loop:** Oturum başına maks `15` başarılı başvuru kotası (`Easy Apply Yok` ve zaten başvurulmuş ilanlar kotadan düşülmez) ve 5 saniye otomatik onaylı **`E | H | B`** (Evet / Hayır / Bekle) son kontrol mekanizması.
- **Geri Dönüş & Sonuç Takibi (Feedback Loop):**
  - Gmail IMAP (`limit=500`, başlık ön filtreli `BODY.PEEK[]` ile okunmamış durumunu bozmadan) üzerinden gelen kutusunu tarama ve günlük LinkedIn başvuru onaylarını sayma.
  - Gelen şirket e-postalarını Regex (`application_rejected` fast-path dahil) + **`gemini-3.5-flash-lite`** LLM (`429` hız sınırı korumalı) ile sınıflandırma; `Mülakat` sonuçlarını Sheets'te **`Favori`** olarak işaretleme, Türkçe `İ/I` ASCII-katlamalı + çekirdek şirket kelimesi eşleştirmesi (`Astor Enerji` ↔ `ASTOR A.Ş.`) ve sade gruplanmış özet raporu.

---

## 🧠 Akıllı Form Yanıtlama ve Başvuru Kuralları

LinkedIn Easy Apply botu, aday profilindeki (`cv_profile.yaml`) parametreleri ve sektör dinamiklerini gözeterek savunmacı kurallarla çalışır:

1. **Deneyim Yılında "Asla 0 Yok" Kuralı:**
   - C#, C#/.NET, Unity, Python, SQL gibi bilinen alanlarda otomatik olarak **`3`**,
   - Tek başına `.NET Core` / `ASP.NET` sorularında **`1`**,
   - Bilinmeyen / listelenmeyen teknolojilerde asla `0` değil, minimum **`1`** yıl girilir; LinkedIn'in önceden `"0"` olarak doldurduğu alanların da üzerine yazılır.
2. **Yabancı Dil Bariyeri:**
   - Profilde bulunmayan dillerde (Çince, Fransızca, İspanyolca vb.) açılır menülerde *"None / Yok / Bilmiyorum"* veya en düşük temel seviye seçilir.
3. **Maaş Beklentisi Optimizasyonu:**
   - Net aylık ve yıllık maaş beklentileri (TL ve USD) `cv_profile.yaml` üzerinden dinamik okunur; aralık menülerinde en yakın bant seçilir.
   - Maaş kontrolü konuşma dili kurallarından **önce** çalışır; *"Turkish Liras"* veya *"2027 yılı için ücret beklentiniz"* gibi ifadeler dil veya deneyim yılı kuralıyla karışmaz.
4. **Akademik / Savunma Sanayii & Ehliyet Soruları:**
   - ÖSYM sıralaması, lisans not ortalaması (GPA/AGNO/GANO), TÜBİTAK/Bakanlık/AB projesi, ALES 90+ (`\bales\b` ile `sales` karışmaz), mezuniyet sonrası toplam deneyim ve sürücü belgesi soruları `cv_profile.yaml` üzerinden deterministik yanıtlanır.
5. **Özel Uygunluk, Beyan ve Çalışma Modeli Soruları:**
   - Geçmiş çalışma (*worked for us before*), akraba/tanıdık (*related to or know anyone*) ve adli sicil/mahkeme/polis soruları otomatik olarak **`No / Hayır`** yanıtlanır.
   - Doğruluk beyanı (*I certify that the information...*), bağlı/grup şirket KVKK değerlendirme onayı ile hibrit/ofis çalışma modeli sorularına **`Yes / Evet`** verilir.
6. **Feed Koruması & React Doğrulama Senkronizasyonu:**
   - LinkedIn'in varsayılan olarak seçili getirdiği *"şirketi takip edin"* kutucuğu otomatik kaldırılır (`uncheck`); zorunlu sözleşme/onay kutucukları işaretlenir.
   - Kontrollü React radio ve checkbox alanlarına gerçek `click` olayı gönderilir; doğrulama hatası sürerse sistem bir kez otomatik `resync` + yeniden deneme yapar.
7. **Dinamik DOM & Etiket Çıkarımı:**
   - Form elemanlarının etiketleri `fieldset`/`legend`, `aria-labelledby`, `<label for="...">`, parent kapsayıcılar ve `<legend>` katmanlarından okunarak jenerik `aria-label` veya radio seçenek metni çakışmaları engellenir.

---

## 📂 Proje Mimarisi

```
job-radar/
├── src/
│   ├── core/                       # Çekirdek İş Mantığı & Modeller
│   │   ├── application_generator.py # Gemini LLM Cover Letter & Easy Apply soru yanıtlayıcı
│   │   ├── cv_engine.py            # Dinamik CV seçici & Playwright JIT PDF derleyici
│   │   ├── email_classifier.py     # E-posta yanıtlarını (Ret/Mülakat) analiz eden motor
│   │   ├── models.py               # Pydantic veri şemaları (Job, Score, Status)
│   │   ├── nlp_processor.py        # TF-IDF, metin temizleme ve dil tespiti
│   │   ├── scorer.py               # Hibrit skorlama algoritması (Regex + NLP)
│   │   └── scoring_service.py      # Servis katmanı ve bağımlılık yönetimi
│   ├── clients/                    # Harici Entegrasyonlar ve Botlar
│   │   ├── easy_apply_client.py    # Playwright LinkedIn Easy Apply & sınıflandırıcı istemci
│   │   ├── external_apply_client.py # Harici ATS (Lever/Greenhouse/Ashby/Workable/Breezy) istemcisi
│   │   ├── email_client.py         # SMTP E-posta başvuru gönderim istemcisi
│   │   ├── gmail_tracker.py        # Gmail IMAP yanıt tarama & günlük Easy Apply sayacı
│   │   ├── jsearch_client.py       # RapidAPI JSearch REST istemcisi
│   │   ├── kariyer_scraper.py      # Kariyer.net Playwright scraper
│   │   ├── linkedin_scraper.py     # LinkedIn Playwright stealth scraper
│   │   ├── rss_sources.py          # WeWorkRemotely & Himalayas RSS okuyucu
│   │   └── sheets_client.py        # Google Sheets API & Smart Chips yöneticisi
│   └── utils/                      # Yapılandırma ve Yardımcı Araçlar
│       ├── config.py               # Ortam değişkenleri ve katsayılar
│       ├── corpus.py               # NLP durak kelimeler ve anahtar kelime havuzu
│       ├── logger.py               # Türkçe uyumlu merkezi loglama sistemi
│       ├── quota.py                # Günlük 35 Easy Apply kotası (11:00 sıfırlama + yerel kayıt)
│       ├── text_norm.py            # Türkçe karakter (İ/ı, Ş/ş) normalizasyonu
│       └── showcase.py             # Mimari ve SOLID prensipleri sunum aracı
├── tests/                          # 99 Adet Pytest Birim Testi
├── cv_suite/                       # Katalog ve Üretilen Sıcak PDF CV'ler
├── cv_profile.example.yaml         # Örnek aday profili şablonu
├── cv_profile.yaml                 # Aday yetkinlik, dil, maaş profili (Gitignore korumalı)
├── master_profile.md               # Gerçek proje kaynak dosyası (Gitignore korumalı)
├── linkedin_state.json             # Oturum çerezleri (Gitignore korumalı)
├── easy_apply_history.json         # Yerel günlük Easy Apply geçmişi (Gitignore korumalı)
├── main.py                         # İnteraktif CLI konsol arayüzü
├── requirements.txt                # Python bağımlılıkları
└── README.md
```

---

## ⚙️ Kurulum

### 1. Depoyu Klonlayın ve Sanal Ortam Oluşturun

```bash
git clone https://github.com/taylan1477/Job-Radar.git
cd Job-Radar

# Sanal ortam
python -m venv venv
# Windows:
venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate
```

### 2. Bağımlılıkları ve Tarayıcı Motorunu Yükleyin

```bash
pip install -r requirements.txt
playwright install chromium
```

### 3. Çevre Değişkenlerini Tanımlayın (`.env`)

Proje kök dizininde bir `.env` dosyası oluşturun:

```env
# Google Sheets Entegrasyonu
GOOGLE_CREDENTIALS_FILE=credentials.json
SPREADSHEET_ID=your_spreadsheet_id

# Gemini AI (Ön yazı üretimi, form yanıtlama ve e-posta sınıflandırma için)
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite

# JSearch API (Opsiyonel)
JSEARCH_API_KEY=your_jsearch_api_key

# E-Posta Başvurusu ve Yanıt Takibi (Gmail App Password)
GMAIL_USER=your_email@gmail.com
GMAIL_APP_PASSWORD=your_gmail_app_password

# CV Dosya Yolu ve Geçici Cover Letter Klasörü
CV_PATH=cv.pdf
TEMP_COVER_LETTER_DIR=cv_suite/temp_cover_letters

# Başvuru Skor, Kota ve Onay Ayarları
MIN_APPLICATION_SCORE=3.3
MAX_APPLICATION_SCORE=4.3
MAX_APPLICATIONS_PER_RUN=15
DAILY_EASY_APPLY_LIMIT=35
DAILY_EASY_APPLY_RESET_HOUR=11
CONFIRM_TIMEOUT_SECONDS=5
```

### 4. Aday Profilinizi Düzenleyin (`cv_profile.yaml`)

Kendi yetkinliklerinizi, deneyim yıllarınızı, konuşma dillerinizi ve maaş beklentinizi [`cv_profile.yaml`](cv_profile.yaml) dosyasından yapılandırın. CV dosyanızı proje kök dizinine `cv.pdf` olarak ekleyin.

---

## ▶️ Kullanım (İnteraktif Konsol Menüsü)

Uygulamayı başlatın:

```bash
python main.py
```

Açılan konsol menüsü:

```text
=======================================================
  Job Radar v1.0 - Otonom Başvuru & Takip Sistemi
=======================================================

  [TARAMA & VERİ]
  1. Tam çalıştır (Tüm kaynakları tara -> Sheets'e yaz)
  2. Temiz çalıştır (İşaretlenmemişleri sil + Tüm kaynakları tara)
  3. API'siz çalıştır (LinkedIn + RSS, JSearch yok)
  4. Sadece API (JSearch)
  5. Dry Run (Konsola yazdır, Sheets'e yazma)
  6. Tabloyu Düzelt (Başlık/Sütun/Tarih/Smart Chips)

  [OTONOM BAŞVURU & TAKİP]
  7. LinkedIn Oturumu Aç (Tek seferlik session kaydet)
  8. Otonom Başvuru Yap (Easy Apply + E-Posta | Onaylı)
  9. E-posta Yanıtlarını Kontrol Et (Gmail IMAP Sync)
  10. Easy Apply Sınıflandır (Başvuru yapmaz -> Easy Apply Yok / Süre Bitti işaretler)
  11. Çıkış
```

### 🎯 Adım Adım Otonom Başvuru Akışı:

1. **İlk Kurulumda Oturum Açma (Menü 7):**
   - Açılan Chromium penceresinde LinkedIn hesabınıza bir defaya mahsus manuel giriş yapın. Çerezler `linkedin_state.json` içine güvenle kaydedilir; sonraki tüm başvurular bu oturum üzerinden bot engeline takılmadan çalışır.
2. **Easy Apply Ön Sınıflandırma (Menü 10 — Önerilen):**
   - Başvuru yapmadan seçilen skor aralığındaki LinkedIn ilanlarını tarar; `Easy Apply Yok`, `Süre Bitti` ve zaten başvurulmuş (`Başvuruldu`) ilanları tabloda işaretleyerek sonraki oturumlarda zaman kaybını önler.
3. **Başvuru Pipeline'ı (Menü 8):**
   - Başlangıçta günlük LinkedIn Easy Apply kullanımı (`X/35`, kalan ve `11:00` sıfırlama saati) gösterilir; limit doluysa 36. deneme yapılmaz.
   - Hedef Skor Aralığını girin (varsayılan `3.3 - 4.3`) ve Kanal Seçimi yapın:
     - **`1. Sadece LinkedIn Easy Apply`** *(günlük 35 limiti aktif)*
     - **`2. Sadece Harici Başvurular`** *(`Easy Apply Yok` ve harici ATS/URL ilanları — Lever, Greenhouse, Ashby, Workable, Breezy; günlük 35 limitinden bağımsız)*
   - Form hazır olduğunda `✓ Form hazır — Gönderilsin mi? (E | H | B)` sorulur; **`5` saniye** içinde yanıt verilmezse otomatik onaylanır, **`B`** (Bekle) ile geri sayım süresiz durdurulur.
4. **Gmail Yanıt Takibi (Menü 9):**
   - Şirketlerden gelen ret, mülakat daveti veya alındı e-postalarını tarayarak Google Sheets üzerindeki Durum sütununu otomatik güncelleyin.

---

## 📊 Skorlama Matrisi

```text
Toplam Skor = (Alan Puanı × 0.3) + (Lokasyon Puanı × 0.4) + (Level Puanı × 0.3) + Platform Bonusu
```

| Alan | Puan | | Lokasyon | Puan | | Level | Puan |
| :--- | :---: | - | :--- | :---: | - | :--- | :---: |
| **gamedev** | 5 | | **ankara** | 5 | | **junior** | 5 |
| **c#** | 4 | | **remote** | 5 | | **entry** | 5 |
| **c++** | 4 | | **hybrid_ankara** | 5 | | **mid** | 2 |
| **python** | 4 | | **türkiye** | 3 | | **senior** | -10 |
| **mobile** | 3 | | **istanbul** | 3 | | **lead** | -15 |
| **yazılım** | 2 | | **avrupa** | 1 | | **bilinmiyor**| 0 |
| **LinkedIn Bonusu** | **+1.0** | | **Harici İlan Cezası** | **-1.0** | | **Yabancı Dil Bariyeri** | **-10 (Dead)** |

---

## 🧪 Testler

Sistemdeki tüm algoritmalar, soru yanıtlayıcılar ve güvenlik bariyerleri Pytest ile doğrulanmaktadır:

```bash
python -m pytest tests/
```

```text
tests/test_cv_engine.py ............                                     [ 12%]
tests/test_easy_apply.py .............................                   [ 41%]
tests/test_email_classifier.py ..........                                [ 51%]
tests/test_email_client.py ...                                           [ 54%]
tests/test_external_apply.py ........                                    [ 62%]
tests/test_lang.py .                                                     [ 63%]
tests/test_quota.py .......                                              [ 70%]
tests/test_scorer.py ..                                                  [ 72%]
tests/test_scoring_service.py .........                                  [ 81%]
tests/test_security.py .......                                           [ 88%]
tests/test_sheets_client.py ...........                                  [100%]

======================== 99 passed in 152.35s (0:02:32) ========================
```

---

## 🛠 Kullanılan Teknolojiler

- **Programlama:** Python 3.10+ (Type Hinting, Dataclasses)
- **Web Otomasyonu:** Playwright (Chromium Stealth, Multi-step Form Handling)
- **Yapay Zeka (LLM):** Google Gemini 3.5 Flash-Lite (`google-genai` SDK)
- **NLP & Metin Analizi:** Scikit-learn (TF-IDF), Regular Expressions, Pandas
- **Entegrasyonlar:** Google Sheets API (`gspread`), Gmail IMAP / SMTP
- **Veri Doğrulama & Test:** Pydantic v2, Pytest

---

## 🗺 Geliştirme Yol Haritası (Roadmap)

### ✅ Tamamlanan Aşamalar (Completed Milestones)

- [x] **v0.7 — Veri Madenciliği, NLP Skorlama & Google Sheets Dashboard**
  - Çok kaynaklı veri toplama (LinkedIn Stealth Scraper, JSearch REST API, Kariyer.net, Himalayas & WeWorkRemotely RSS).
  - Hibrit skorlama (TF-IDF + Regex), dil bariyeri filtreleme ve Google Sheets Smart Chips entegrasyonu.
  - LLM destekli kişiselleştirilmiş Ön Yazı (Cover Letter) ve Soğuk E-Posta taslağı hazırlama motoru.
- [x] **v0.8 — Çift Kanallı Otonom Başvuru & Dinamik CV Motoru**
  - Playwright ile LinkedIn Easy Apply tam otonom form doldurma, soru yanıtlama ve güvenlik kotası.
  - İlan metninden İK e-postalarını ayıklayarak dinamik ön yazı ve PDF CV ekli otomatik başvuru.
  - **Dinamik CV Seçim & JIT PDF Derleyici:** Hibrit Karar Matrisi (Skor $\ge 4.0$ veya Harici $\rightarrow$ Mod 2 JIT tek sayfa A4 PDF; Standart Easy Apply $\rightarrow$ Mod 1 Katalog Eşleme).
  - Kontrollü Yetkinlik Konumlandırması (Bilinen $\rightarrow$ *Proficient*, Talep Edilen $\rightarrow$ *Intermediate*).
- [x] **v0.9 — Geri Dönüş & Sonuç Takibi (Feedback Loop)**
  - Gmail IMAP gelen kutusu tarama ve şirket yanıtlarını çekme.
  - Hibrit E-posta Sınıflandırıcı (Regex + Gemini LLM) ile Mülakat / Ret tespiti.
  - Google Sheets tablosundaki durumları anlık olarak senkronize etme.
- [x] **v1.0 — Kararlı Easy Apply, Ön Sınıflandırıcı & Günlük 35 Kota Koruması**
  - LinkedIn kayıtlı 4 katalog CV kartından sıfır upload seçim (`mode: catalog`), React radio/checkbox `click` + otomatik `resync`.
  - Sadeleştirilmiş `E | H | B` (Bekle) onay akışı ve 5 saniye otomatik onay geri sayımı.
  - Menü 10 (`Easy Apply Sınıflandır`) ön tarama modu ve Windows IPv4 öncelikli retry'lı Sheets entegrasyonu.
  - Gmail IMAP + yerel atomik geçmiş (`easy_apply_history.json`) ile **günlük 35 LinkedIn Easy Apply** limiti (`11:00` sıfırlama, 36. denemeyi engelleme).
- [x] **v1.1 — Harici ATS Otomasyonu, Gemini 3.5 Flash-Lite & Gelişmiş Gmail Sync**
  - `ExternalApplyClient` (Lever, Greenhouse, Ashby, Workable, Breezy; 3-hop yönlendirme, *Apply To Position*, asenkron CV parser sonrası `Current company` temizliği, ilan açıklamasıyla Gemini Cover Letter ve CAPTCHA/giriş duvarlarında manuel devir).
  - Kanal seçimi `1. Sadece LinkedIn Easy Apply` ve `2. Sadece Harici Başvurular` (35/gün limitinden bağımsız) olarak sadeleştirildi.
  - `gemini-2.5-flash` → merkezi `GEMINI_MODEL=gemini-3.5-flash-lite` geçişi; Gmail Sync (`limit=500`, başlık ön filtresi, `BODY.PEEK[]`, Türkçe `İ/I` şirket + başlık eşleştirme ve filtrelenmiş `get_applied_jobs()`).
  - Akademik/savunma sanayii (ÖSYM, GPA, TÜBİTAK, ALES, mezuniyet sonrası deneyim), sürücü belgesi, bağlı şirket onayı ve `"Turkish Liras"` maaş öncelik kuralları + radio-group `legend` etiketi düzeltmesi.
- [x] **v1.2 — Kanal 2 Geçici Cover Letter PDF, Sade Gmail Sync & LinkedIn SDUI Sertleştirmesi**
  - Kanal 2 için önerilen CV adı + tam yol + gerekçe loglaması; isteğe bağlı (`E/H`) tek aktif geçici **Cover Letter A4 PDF** (`cv_suite/temp_cover_letters/`, otomatik TR/EN, dosya yükleme + `<textarea>` yeniden kullanımı, oturum/`Ctrl+C` sonunda otomatik temizlik).
  - Sade gruplanmış Gmail Sync raporu, `application_rejected` regex fast-path, `429` devre kesici, `assessment` yanlış pozitif düzeltmesi, `Mülakat → Favori` eşlemesi ve çekirdek şirket kelimesi eşleştirmesi (`Astor Enerji` ↔ `ASTOR A.Ş.`).
  - `Şu an başvuru kabul etmiyor` süre bitimi tespiti, `is_linkedin_job_url()` ile `/in/` kişi profili filtresi (scraper + runner) ve LinkedIn SDUI `.or_()` seçici + aynı-ilan-ID `href` düzeltmesi.

---

### 🚀 Gelecek Hedefler (Future Roadmap / v1.1+)

| Özellik | Açıklama | Zorluk | Öncelik |
| --------- | ---------- | -------- | --------- |
| **Şirket Kara Liste (Blocklist)** | Belirli şirketlerin ilanlarını otomatik filtreleme, puan kırma veya başvurudan muaf tutma | ⭐ (1/5) | Orta |
| **Telegram / Discord Bildirim Botu** | Yeni yüksek skorlu ilanları ve gelen mülakat davetlerini anlık mesajla bildirme | ⭐⭐ (2/5) | Yüksek |
| **A/B Test & Yanıt Analitiği** | Farklı ön yazı tonlarının ve başvuru saatlerinin geri dönüş oranlarını analiz etme | ⭐⭐⭐ (3/5) | Orta |
| **Çoklu Platform Otonom Başvuru** | LinkedIn Easy Apply'a ek olarak Kariyer.net ve Indeed için de otomatik başvuru desteği | ⭐⭐⭐⭐ (4/5) | Yüksek |
| **Multi-User & Cloud Database** | Yerel dosya yapısından PostgreSQL / Supabase ve bulut mimarisine geçiş | ⭐⭐⭐⭐ (4/5) | Düşük |

---

## 📄 Lisans

Bu proje [MIT Lisansı](LICENSE) kapsamında lisanslanmıştır. Kendi iş arama süreçleriniz için serbestçe çatallayabilir ve geliştirebilirsiniz.
