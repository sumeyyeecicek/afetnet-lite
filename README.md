# AFETNET-Lite

AFETNET-Lite, deprem ve büyük ölçekli afetlerde internet ve GSM altyapısının kesildiği koşullarda kullanılmak üzere geliştirilmiş, tamamen çevrimdışı çalışabilen bir afet rota planlama, ekip görevlendirme ve karar destek uygulamasıdır.

## Projenin Amacı

Afet anında iletişim hatları çöktüğünde yolların kapanması, enkaz ihbarlarının önceliklendirilmesi ve arama-kurtarma, sağlık ve itfaiye ekiplerinin doğru hedeflere yönlendirilmesi kritik önem taşır. AFETNET-Lite, önceden indirilmiş gerçek yol ağları ve yerel bir makine öğrenmesi modeli kullanarak internet bağlantısına ihtiyaç duymadan saha koordinasyonu sağlar.

## Öne Çıkan Özellikler

- **Çevrimdışı Harita ve Dinamik Rotalama:** Erzurum'un üç merkez ilçesi (Yakutiye, Palandöken ve Aziziye) için gerçek OpenStreetMap yol ağları ve çevrimdışı harita altlıkları kullanılır. A* ve Dijkstra algoritmaları ile rota hesaplanır; ağır araçlar için ana cadde önceliği uygulanabilir. Kapanan yollar haritada işaretlendiğinde alternatif rotalar anında yeniden hesaplanır.
- **Çoklu Uzmanlık Görevlendirme:** Her enkaz ihbarı için gereken uzmanlıklar (AFAD Arama-Kurtarma, UMKE ve İtfaiye) ayrı ayrı seçilir ve takip edilir. Bir ekip kendi görevini tamamladığında doğrudan sıradaki uygun hedefe veya destek isteyen ekibe yönlendirilir; hedef ancak tüm uzmanlıklar tamamlandığında kapanır.
- **Açıklanabilir Karar Destek (TOPSIS + Random Forest):** Gelen ihbarlar hem çok kriterli karar verme yöntemi (TOPSIS) hem de eğitilmiş Random Forest sınıflandırıcısı ile değerlendirilir. İki yöntem farklı öncelik öngördüğünde komuta ekranında uyuşmazlık uyarısı ve her iki yöntemin gerekçesi açıkça gösterilir; nihai karar saha komutanına bırakılır.
- **İnternetsiz Yerel Ağ (LAN) Desteği:** Masaüstü komuta uygulaması aynı yerel Wi-Fi veya mobil hotspot ağı üzerinde yerel bir web sunucusu başlatır. Saha ekipleri QR kod ve yetkili PIN kodu (`2525`) ile görev ve cadde bazlı rota özetlerini telefonlarından takip edip durum/destek bildirimi yapabilir; gönüllüler ise PIN gerekmeden enkaz ve kapalı yol ihbarı gönderebilir.
- **Oturum ve Raporlama:** Aktif saha durumu metin raporu olarak dışa aktarılabilir ve elektrik kesintisi gibi durumlara karşı oturum dosyası (`.json`) olarak kaydedilip geri yüklenebilir.

## Uygulama Görünümleri

### Saha Haritası (Çevrimdışı Dinamik Rotalama & Çoklu Ekip)
![AFETNET-Lite Saha Haritası](docs/screenshot_map.jpg)

### Komuta Danışmanı — Aktif Enkaz İhbarları & Ekip Durumu
![AFETNET-Lite Komuta Danışmanı Aktif](docs/screenshot_advisor_active.png)

### Komuta Danışmanı — Bölge Geneli (200 Mahalle & TOPSIS / Random Forest)
![AFETNET-Lite Komuta Danışmanı Bölge Geneli](docs/screenshot_advisor_region.png)

### İnternetsiz Yerel Ağ (LAN) & QR Kod Bağlantısı
![AFETNET-Lite Yerel Ağ LAN](docs/screenshot_lan_qr.png)

## Kurulum ve Çalıştırma

```powershell
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
.venv\Scripts\python.exe -m src.app_tk
```

Otomatik testleri çalıştırmak için:

```powershell
.venv\Scripts\python.exe -m pytest -v
```
