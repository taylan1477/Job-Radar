# 🎯 Job Radar v1.0 — Otonom İş Arama, Başvuru ve Takip Sistemi

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Playwright](https://img.shields.io/badge/Playwright-Automation-45ba4b?logo=playwright&logoColor=white)](https://playwright.dev/)
[![Gemini AI](https://img.shields.io/badge/Gemini%20AI-2.5%20Flash-8E75C2?logo=google&logoColor=white)](https://ai.google.dev/)
[![Tests](https://img.shields.io/badge/Tests-76%20Passed-success)](tests/)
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
   LinkedIn / API      TF-IDF + Regex       Smart Chips         Easy Apply / Mail      IMAP + AI Analiz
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
  - **E-Posta İK Başvurusu:** İlan metninden çıkarılan İK iletişim adreslerine Gemini ile üretilmiş kişiselleştirilmiş Cover Letter ve PDF CV ile otomatik başvuru.
  - **Human-in-the-Loop:** Oturum başına maks `15` başarılı başvuru kotası (`Easy Apply Yok` ve zaten başvurulmuş ilanlar kotadan düşülmez) ve 5 saniye otomatik onaylı **`E | H | B`** (Evet / Hayır / Bekle) son kontrol mekanizması.
- **Geri Dönüş & Sonuç Takibi (Feedback Loop):**
  - Gmail IMAP (`BODY.PEEK` ile okunmamış durumunu bozmadan) üzerinden gelen kutusunu tarama ve günlük LinkedIn başvuru onaylarını sayma.
  - Gelen şirket e-postalarını Regex + LLM ile sınıflandırma (`Mülakat/Görüşme`, `Reddedildi`, `Alındı`) ve Sheets tablosundaki durumları otomatik senkronize etme.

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
   - *"2027 yılı için ücret beklentiniz"* gibi yıl ifadesi içeren ücret soruları deneyim yılıyla karıştırılmadan doğrudan maaş sorusu olarak sınıflandırılır.
4. **Özel Uygunluk, Beyan ve Çalışma Modeli Soruları:**
   - Geçmiş çalışma (*worked for us before*), akraba/tanıdık (*related to or know anyone*) ve adli sicil/mahkeme/polis soruları otomatik olarak **`No / Hayır`** yanıtlanır.
   - Doğruluk beyanı (*I certify that the information...*) ile hibrit/ofis çalışma modeli sorularına **`Yes / Evet`** verilir.
5. **Feed Koruması & React Doğrulama Senkronizasyonu:**
   - LinkedIn'in varsayılan olarak seçili getirdiği *"şirketi takip edin"* kutucuğu otomatik kaldırılır (`uncheck`); zorunlu sözleşme/onay kutucukları işaretlenir.
   - Kontrollü React radio ve checkbox alanlarına gerçek `click` olayı gönderilir; doğrulama hatası sürerse sistem bir kez otomatik `resync` + yeniden deneme yapar.
6. **Dinamik DOM & Etiket Çıkarımı:**
   - Form elemanlarının etiketleri `aria-labelledby`, `<label for="...">`, parent kapsayıcılar ve `<legend>` katmanlarından okunarak jenerik `aria-label` çakışmaları engellenir.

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
├── tests/                          # 76 Adet Pytest Birim Testi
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

# Gemini AI (Ön yazı üretimi ve soru yanıtlama için)
GEMINI_API_KEY=your_gemini_api_key

# JSearch API (Opsiyonel)
JSEARCH_API_KEY=your_jsearch_api_key

# E-Posta Başvurusu ve Yanıt Takibi (Gmail App Password)
GMAIL_USER=your_email@gmail.com
GMAIL_APP_PASSWORD=your_gmail_app_password

# CV Dosya Yolu
CV_PATH=cv.pdf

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
   - Hedef Skor Aralığını girin (varsayılan `3.3 - 4.3`) ve Kanal Seçimi yapın (`1. Tümü`, `2. Sadece LinkedIn Easy Apply`, `3. Sadece E-Posta`).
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
tests/test_cv_engine.py ...........                                      [ 14%]
tests/test_easy_apply.py ........................                        [ 46%]
tests/test_email_classifier.py .....                                     [ 52%]
tests/test_email_client.py ...                                           [ 56%]
tests/test_lang.py .                                                     [ 57%]
tests/test_quota.py .....                                                [ 64%]
tests/test_scorer.py ..                                                  [ 67%]
tests/test_scoring_service.py .........                                  [ 78%]
tests/test_security.py .......                                           [ 88%]
tests/test_sheets_client.py .........                                    [100%]

============================= 76 passed in 56.13s =============================
```

---

## 🛠 Kullanılan Teknolojiler

- **Programlama:** Python 3.10+ (Type Hinting, Dataclasses)
- **Web Otomasyonu:** Playwright (Chromium Stealth, Multi-step Form Handling)
- **Yapay Zeka (LLM):** Google Gemini 2.5 Flash (`google-genai` SDK)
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
