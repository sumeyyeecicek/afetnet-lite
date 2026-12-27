# AFETNET-Lite

**İnternetsiz (Offline-First) Dinamik Afet Rotalama, Çoklu Ekip Görevlendirme ve Açıklanabilir Karar Destek Sistemi**

AFETNET-Lite, deprem ve büyük ölçekli afetlerde internet ve GSM altyapısı kesildiğinde dahi yerel bilgisayar üzerinde tam çevrimdışı çalışan bir **Komuta Merkezi masaüstü uygulaması** ile aynı yerel Wi-Fi/Hotspot ağı üzerinden telefon/tabletlerden erişilen **Saha Ekibi (`/ekip`)** ve **Gönüllü (`/gonullu`)** web arayüzlerini tek çatı altında birleştirir.

---

## Sistem Mimarisi

```mermaid
flowchart LR
    subgraph Desktop["Komuta Merkezi (Masaüstü — CustomTkinter + Matplotlib)"]
        MAP["Çevrimdışı OSM Harita & A*/Dijkstra Rotalama"]
        ML["Komuta Danışmanı (TOPSIS + Random Forest)"]
        SESS["Oturum Kaydet / Yükle (.json) & Durum Raporu (.txt)"]
    end

    subgraph LAN["Yerel Ağ Sunucusu (0.0.0.0:8080 — İnternetsiz Wi-Fi / Hotspot)"]
        EKIP["/ekip (PIN: 2525) — Görev, Rota Özeti, Destek & Tamamlandı"]
        GON["/gonullu (Açık) — Enkaz İhbarı & Kapalı Yol Bildirimi"]
    end

    Desktop <--> LAN
```

---

## Temel Özellikler

### 1. Çevrimdışı Bölge Paketleri (Erzurum Merkez İlçeleri)
Gerçek OpenStreetMap (`osmnx`) sürüş ağı ve çevrimdışı `Esri.WorldStreetMap` harita altlıkları diskten yüklenir:

| İlçe Paketi | Düğüm (Node) | Kenar (Edge) | Etiket | Güvenli Toplanma Alanı |
| :--- | :---: | :---: | :---: | :---: |
| **Yakutiye / Erzurum** | `1.722` | `4.541` | `14` | `4` |
| **Palandöken / Erzurum** | `1.053` | `2.923` | `10` | `4` |
| **Aziziye / Erzurum** | `748` | `1.856` | `10` | `4` |

### 2. Dinamik Rotalama ve Çoklu Uzmanlık Görevlendirmesi
- **Algoritmalar:** `A*` ve `Dijkstra`, ağır araçlar için **Ana Cadde Önceliği** (`0.85` ana yol / `1.25` ara sokak ağırlıklandırması).
- **Ortak Uzmanlık Sevk Sistemi:** Her enkaz hedefinde `AFAD-AK` (Arama-Kurtarma), `UMKE` (Sağlık) ve `İTFAİYE` (Ağır Araç / Yangın) ihtiyaçları ayrı ayrı seçilir ve tamamlanır (`✓ AK Bitti`, `✓ UMKE Bitti`, `✓ İTF Bitti`).
- **Öncelikli Destek Yönlendirmesi:** Herhangi bir hedefte `Destek Gerekli` bildirildiğinde boşa çıkan (`Müsait`) ekip normal hedeflerden önce doğrudan o hedefe destek rotasıyla yönlendirilir.
- **Graf Kopması Koruması:** Kapalı yollar nedeniyle ulaşılabilir rota kalmadığında hem masaüstünde hem `/ekip` ekranında kırmızı uyarı gösterilir.

### 3. Komuta Danışmanı (TOPSIS + Random Forest)
- **Veri Seti:** Erzurum'un 3 merkez ilçesi için 600 mahalle (ilçe başı 200), `oncelik_sinifi` etiketleri TOPSIS'ten bağımsız doğrusal olmayan uzman kural seti + kontrollü gürültü ile üretilmiştir.
- **Model Performansı (`random_state=42`, %80/%20 bölünme):** Test doğruluğu **`%81.67`**, Macro F1 **`0.80`**, `Kritik` sınıfı F1 **`0.77`** (hiçbir `Kritik` mahalle `Düşük`/`Orta` tahmin edilmez).
- **Özellik Önemleri:** Hasar İhbarı (`%28.77`), Erişilebilirlik (`%24.09`), Ortalama Bina Yaşı (`%21.58`), Yaşlı/Çocuk Oranı (`%13.43`), Nüfus (`%12.12`).
- **Uyuşmazlık Uyarısı:** TOPSIS sıralaması ile Random Forest sınıfı ayrıştığında (ör. Yakutiye'de `19/200` mahalle) her iki yöntemin gerekçesi ayrı ayrı sunulur ve nihai karar komutana bırakılır.

### 4. İnternetsiz Yerel Ağ (LAN) & Oturum Kalıcılığı
- **Saha Ekibi (`/ekip`):** `2525` PIN korumalıdır; haritada konumlandırılmamış ekipler için butonlar kilitlenir (`HTTP 409`), konumlu ekipler adım adım cadde bazlı **Rota Özeti** görür ve anlık durum/destek/tamamlama bildirir.
- **Gönüllü (`/gonullu`):** PIN gerektirmez; bölgenin cadde/mahalle listesinden nokta atışı **Enkaz İhbarı** ve **Kapalı Yol / Çökme Bildirimi** gönderilebilir.
- **Oturum Kaydet / Yükle (`.json`):** Elektrik kesintisine karşı tüm ilçe durumları (ekipler, ihbarlar, kapalı yollar, merkez üsleri) tek tıkla kaydedilip geri yüklenebilir.

---

## Kurulum ve Çalıştırma

### Python Ortamı ile Çalıştırma
```powershell
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
.venv\Scripts\python.exe -m src.app_tk
```

### Otomatik Testleri Çalıştırma (`pytest`)
```powershell
.venv\Scripts\python.exe -m pytest -v
```

### Bağımsız Windows `.exe` Paketini Derleme
```powershell
.venv\Scripts\pyinstaller.exe --noconfirm AFETNET-Lite.spec
dist\AFETNET-Lite\AFETNET-Lite.exe
```

---

## Proje Yapısı
```text
afetnet_lite/
├── run_afetnet.py            # PyInstaller giriş noktası (stdout/stderr & crash-log korumalı)
├── AFETNET-Lite.spec         # PyInstaller derleme yapılandırması
├── requirements.txt
├── README.md
├── src/
│   ├── config.py             # Bölge paketleri ve frozen/normal dosya yolları
│   ├── osm_fetch.py          # OSM yol ağı, Esri sokak haritası ve etiket indirici
│   ├── routing.py            # A* / Dijkstra rotalama ve kapalı kenar yönetimi
│   ├── generate_dataset.py   # 600 satırlık Erzurum mahalle veri seti üretici
│   ├── decision_engine.py    # TOPSIS + Random Forest eğitimi ve tahmin motoru
│   ├── explain.py            # Türkçe karar gerekçesi ve uyuşmazlık açıklaması
│   ├── lan_server.py         # İnternetsiz Yerel Ağ (LAN) HTTP sunucusu (/ekip, /gonullu)
│   └── app_tk.py             # Komuta Merkezi masaüstü arayüzü
├── tests/
│   └── test_afetnet.py       # Otomatik pytest doğrulama paketi
└── data/
    ├── raw/                  # Çevrimdışı .graphml, _basemap.png/.json ve _labels.json
    ├── processed/            # Sentetik veri seti ve kapalı yol kayıtları
    ├── models/               # Eğitilmiş Random Forest modeli (rf_priority_model.joblib)
    ├── cache/                # Çevrimdışı deprem önbelleği
    └── exports/              # Durum raporları (.txt) ve kaydedilmiş oturumlar (.json)
```
