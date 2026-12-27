"""AFETNET-Lite için 300 satırlık sentetik mahalle afet öncelik veri seti üretir."""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

import numpy as np
import pandas as pd

from src.config import PROCESSED_DATA_DIR, REGION_PACKS, SYNTHETIC_DATASET_PATH

PRIORITY_CLASSES: List[str] = ["Düşük", "Orta", "Yüksek", "Kritik"]

REGION_NEIGHBORHOOD_PREFIXES = {
    "yakutiye_erzurum": [
        "Lalapaşa", "Muratpaşa", "Kazım Karabekir", "Rabia Ana", "Kurtuluş",
        "Mahallebaşı", "Gez", "Ömer Nasuhi Bilmen", "Şükrüpaşa", "Üniversite",
        "Kongre", "Yoncalık", "Çırçır", "Gölbaşı", "Tebrizkapı",
        "Erzincankapı", "Karskapı", "Aşağı Mumcu", "Yukarı Mumcu", "Veyisefendi",
    ],
    "palandoken_erzurum": [
        "Müftü Solakzade", "Yunus Emre", "Hüseyin Avni Ulaş", "Adnan Menderes", "Abdurrahman Gazi",
        "Yenişehir", "Yıldızkent", "Kayakyolu", "Osman Bektaş", "Maksut Efendi",
        "Tuzcu", "Dereboğazı", "Tekederesi", "Börekli", "Güzelyurt",
        "Taşlıgüney", "Konaklı", "Hacısalih Efendi", "Kümbet", "Palandöken Merkez",
    ],
    "aziziye_erzurum": [
        "Saltuklu", "Selçuklu", "Gezköy", "Ilıca", "Dadaşkent",
        "Eski Mahalle", "Yeni Mahalle", "Kahramanlar", "Ömertepe", "Çiğdemli",
        "Alaca", "Beypınarı", "Eğerti", "Gelinkaya", "Kümbet",
        "Söğütlü", "Tepeköy", "Yarımca", "Yoncalık", "Başkent",
    ],
}


def _expert_rule_priority(
    nufus: int,
    hasar_ihbari: int,
    erisilebilirlik: float,
    yasli_cocuk_orani: float,
    ort_bina_yasi: float,
    rng: np.random.Generator,
) -> str:
    """
    TOPSIS'ten bağımsız, doğrusal olmayan uzman kural seti + kontrollü rastgele gürültü.
    Uzmanlar özellikle eski yapı stoğu, hasar yoğunluğu, kırılgan nüfus ve izole kalma
    etkileşimlerine odaklanır; tek başına yüksek nüfus kritik sınıf için yeterli değildir.
    """
    risk_puan = 0.0

    # 1) Yapısal hasar (1-22) ve bina yaşı etkileşimi (doğrusal olmayan uzman eşikleri)
    if hasar_ihbari >= 16:
        risk_puan += 3.6
    elif hasar_ihbari >= 11:
        risk_puan += 2.4
    elif hasar_ihbari >= 6:
        risk_puan += 1.2
    else:
        risk_puan += 0.3

    if ort_bina_yasi >= 42 and hasar_ihbari >= 8:
        risk_puan += 2.1  # Eski bina + belirgin hasar = yüksek çökme riski
    elif ort_bina_yasi >= 34:
        risk_puan += 1.1
    elif ort_bina_yasi <= 15:
        risk_puan -= 0.7  # Yeni yapı stoğu riski azaltır

    # 2) İzole kalma (düşük erişilebilirlik) ve kırılgan nüfus etkileşimi
    if erisilebilirlik <= 3.0:
        risk_puan += 2.2
        if yasli_cocuk_orani >= 0.28:
            risk_puan += 1.1  # Ulaşımı zor + yüksek kırılgan nüfus
    elif erisilebilirlik <= 5.5:
        risk_puan += 0.9
    elif erisilebilirlik >= 8.0:
        risk_puan -= 0.5

    if yasli_cocuk_orani >= 0.34:
        risk_puan += 1.3
    elif yasli_cocuk_orani >= 0.22:
        risk_puan += 0.6

    # 3) Gerçekçi mahalle nüfusu (800-6500) uzman kuralında ikincil faktördür
    if nufus >= 4800 and hasar_ihbari >= 8:
        risk_puan += 0.9
    elif nufus >= 3500:
        risk_puan += 0.3

    # 4) Kontrollü rastgele gürültü (saha belirsizliği / uzman değerlendirme farkı)
    noisy_score = risk_puan + float(rng.normal(0.0, 0.10))

    if noisy_score >= 5.3:
        label_idx = 3  # Kritik
    elif noisy_score >= 3.7:
        label_idx = 2  # Yüksek
    elif noisy_score >= 2.1:
        label_idx = 1  # Orta
    else:
        label_idx = 0  # Düşük

    # %1 olasılıkla komşu sınıfa kayma (etiket gürültüsü)
    if rng.random() < 0.01:
        step = int(rng.choice([-1, 1]))
        label_idx = max(0, min(len(PRIORITY_CLASSES) - 1, label_idx + step))

    return PRIORITY_CLASSES[label_idx]


def _region_profile(region: str) -> Tuple[float, float, float]:
    """Erzurum merkez ilçelerine özgü hafif dağılım farkları: (bina_yasi_ort, hasar_olcek, erisim_ort)."""
    if region == "yakutiye_erzurum":
        return 34.0, 1.08, 5.1  # Eski yapı stoğu yoğun tarihi merkez
    if region == "palandoken_erzurum":
        return 27.0, 1.00, 5.6  # Yoğun konut ve yüksek katlı yapılaşma
    return 24.0, 0.94, 6.0  # aziziye_erzurum (daha yeni planlı yerleşim)


def generate_synthetic_dataset(
    n_samples: int = 600,
    seed: int = 42,
    output_path: Path = SYNTHETIC_DATASET_PATH,
) -> pd.DataFrame:
    """Sentetik mahalle veri setini üretir ve CSV olarak kaydeder."""
    rng = np.random.default_rng(seed)
    regions = list(REGION_PACKS.keys())
    per_region = n_samples // len(regions)
    remainder = n_samples % len(regions)

    rows = []
    mahalle_id = 1

    for idx, region in enumerate(regions):
        count = per_region + (1 if idx < remainder else 0)
        bina_mean, hasar_scale, erisim_mean = _region_profile(region)
        base_names = REGION_NEIGHBORHOOD_PREFIXES[region]

        for i in range(count):
            base_name = base_names[i % len(base_names)]
            sector = (i // len(base_names)) + 1
            mahalle_adi = f"{base_name} Mah." if sector == 1 else f"{base_name}-{sector} Mah."

            nufus = int(np.clip(rng.normal(3300, 1450), 800, 6500))
            hasar_raw = rng.gamma(shape=2.3, scale=4.1 * hasar_scale)
            hasar_ihbari = int(np.clip(round(hasar_raw), 1, 22))
            erisilebilirlik = float(np.round(np.clip(rng.normal(erisim_mean, 2.3), 1.0, 10.0), 2))
            yasli_cocuk_orani = float(np.round(np.clip(rng.beta(3.0, 8.5), 0.05, 0.45), 3))
            ort_bina_yasi = float(np.round(np.clip(rng.normal(bina_mean, 13.0), 5.0, 60.0), 1))

            oncelik_sinifi = _expert_rule_priority(
                nufus=nufus,
                hasar_ihbari=hasar_ihbari,
                erisilebilirlik=erisilebilirlik,
                yasli_cocuk_orani=yasli_cocuk_orani,
                ort_bina_yasi=ort_bina_yasi,
                rng=rng,
            )

            rows.append(
                {
                    "mahalle_id": mahalle_id,
                    "mahalle_adi": mahalle_adi,
                    "bolge": region,
                    "nufus": nufus,
                    "hasar_ihbari": hasar_ihbari,
                    "erisilebilirlik": erisilebilirlik,
                    "yasli_cocuk_orani": yasli_cocuk_orani,
                    "ort_bina_yasi": ort_bina_yasi,
                    "oncelik_sinifi": oncelik_sinifi,
                }
            )
            mahalle_id += 1

    df = pd.DataFrame(rows)
    PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False, encoding="utf-8")
    return df


def main() -> None:
    df = generate_synthetic_dataset()
    print(f"Sentetik veri seti oluşturuldu: {SYNTHETIC_DATASET_PATH} ({len(df)} satır)")
    print("\nBölge dağılımı:")
    print(df["bolge"].value_counts().to_string())
    print("\nÖncelik sınıfı dağılımı:")
    print(df["oncelik_sinifi"].value_counts().reindex(PRIORITY_CLASSES, fill_value=0).to_string())


if __name__ == "__main__":
    main()
