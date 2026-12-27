"""TOPSIS ve Random Forest tahminleri için Türkçe açıklanabilirlik ve uyuşmazlık analizi."""

from __future__ import annotations

import argparse
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from src.config import DEFAULT_REGION, REGION_PACKS, SYNTHETIC_DATASET_PATH
from src.decision_engine import (
    CRITERIA_IS_BENEFIT,
    FEATURE_COLS,
    evaluate_neighborhoods,
    load_model_bundle,
)

FEATURE_LABELS_TR: Dict[str, str] = {
    "nufus": "nüfus",
    "hasar_ihbari": "hasar ihbarı",
    "erisilebilirlik": "erişilebilirlik",
    "yasli_cocuk_orani": "yaşlı/çocuk oranı",
    "ort_bina_yasi": "ortalama bina yaşı",
}


def _feature_risk_level(
    feature: str, value: float, series: pd.Series
) -> Tuple[float, str]:
    """
    Bir özelliğin referans dağılıma göre risk yüzdeliğini (0-1) ve Türkçe seviye etiketini döndürür.
    Erişilebilirlik düşük olduğunda risk yüksektir.
    """
    pct = float((series <= value).mean())
    if CRITERIA_IS_BENEFIT[feature]:
        risk_pct = pct
        if pct >= 0.80:
            desc = "çok yüksek"
        elif pct >= 0.60:
            desc = "yüksek"
        elif pct >= 0.40:
            desc = "orta düzeyde"
        elif pct >= 0.20:
            desc = "düşük"
        else:
            desc = "çok düşük"
    else:
        risk_pct = 1.0 - pct
        if pct <= 0.20:
            desc = "çok düşük - ulaşım oldukça zor"
        elif pct <= 0.40:
            desc = "düşük - ulaşım kısıtlı"
        elif pct <= 0.60:
            desc = "orta düzeyde"
        elif pct <= 0.80:
            desc = "yüksek - ulaşım elverişli"
        else:
            desc = "çok yüksek - ulaşım çok elverişli"
    return risk_pct, desc


def explain_neighborhood(
    row: pd.Series,
    reference_df: pd.DataFrame,
    model_bundle: Optional[Dict[str, Any]] = None,
    top_k_rank: int = 3,
) -> Dict[str, Any]:
    """
    Seçilen mahalle için özellik önemleri ve mahalle değerlerine dayalı Türkçe gerekçe
    ile TOPSIS-ML uyuşmazlık analizi üretir.
    """
    bundle = model_bundle if model_bundle is not None else load_model_bundle()
    importances: Dict[str, float] = bundle["metrics"]["feature_importances"]

    ml_class = str(row["ml_tahmin_sinifi"])
    ml_conf = float(row["ml_guven"])
    topsis_rank = int(row["topsis_sirasi"])
    topsis_score = float(row["topsis_skoru"])
    total_rows = len(reference_df)

    # Özellik bazlı risk katkısı ve seviye analizi
    feature_details: List[Dict[str, Any]] = []
    for feat in FEATURE_COLS:
        val = float(row[feat])
        imp = float(importances.get(feat, 0.0))
        risk_pct, level_tr = _feature_risk_level(feat, val, reference_df[feat])
        # Yüksek/Kritik için yüksek riskli faktörler; Düşük/Orta için düşük riskli faktörler öne çıkar
        alignment = risk_pct if ml_class in {"Yüksek", "Kritik"} else (1.0 - risk_pct)
        feature_details.append(
            {
                "feature": feat,
                "label": FEATURE_LABELS_TR[feat],
                "value": val,
                "importance": imp,
                "risk_pct": risk_pct,
                "level_tr": level_tr,
                "score": imp * (0.4 + 0.6 * alignment),
            }
        )

    top_ml_factors = sorted(feature_details, key=lambda d: d["score"], reverse=True)[:3]
    factor_phrases = [f"{d['label']} {d['level_tr']}" for d in top_ml_factors]

    gerekce_metni = (
        f"{row['mahalle_adi']} '{ml_class}' sınıfında tahmin edildi (güven: %{ml_conf * 100:.1f}); "
        f"çünkü özellikle {factor_phrases[0]} ve {factor_phrases[1]} "
        f"(üçüncü etken: {factor_phrases[2]})."
    )

    # Uyuşmazlık tespiti
    is_topsis_high = topsis_rank <= max(top_k_rank, int(round(total_rows * 0.20)))
    is_topsis_low = topsis_rank > int(round(total_rows * 0.50))
    is_ml_high = ml_class in {"Yüksek", "Kritik"}
    is_ml_low = ml_class in {"Düşük", "Orta"}

    uyusmazlik_var = False
    uyusmazlik_uyarisi = ""
    topsis_gerekcesi = ""
    ml_gerekcesi = ""

    # TOPSIS'i en çok yukarı/aşağı çeken özellikler
    topsis_high_drivers = sorted(feature_details, key=lambda d: d["risk_pct"], reverse=True)[:2]
    topsis_low_drivers = sorted(feature_details, key=lambda d: d["risk_pct"])[:2]

    if is_topsis_high and is_ml_low:
        uyusmazlik_var = True
        uyusmazlik_uyarisi = (
            f"UYUŞMAZLIK UYARISI: TOPSIS bu mahalleyi üst sıralarda ({topsis_rank}/{total_rows}, "
            f"skor: {topsis_score:.3f}) konumlandırırken, ML modeli '{ml_class}' sınıfı öngörüyor."
        )
        topsis_gerekcesi = (
            f"TOPSIS gerekçesi: Doğrusal çok kriterli ağırlıklandırmada "
            f"{topsis_high_drivers[0]['label']} ({topsis_high_drivers[0]['level_tr']}) ve "
            f"{topsis_high_drivers[1]['label']} ({topsis_high_drivers[1]['level_tr']}) değerleri "
            f"mahalleyi genel sıralamada yukarı taşıdı."
        )
        ml_gerekcesi = (
            f"ML gerekçesi: Random Forest modeli uzman kurallarından öğrendiği etkileşimlere göre "
            f"{top_ml_factors[0]['label']} ({top_ml_factors[0]['level_tr']}) ve "
            f"{top_ml_factors[1]['label']} ({top_ml_factors[1]['level_tr']}) nedeniyle aciliyetin "
            f"'{ml_class}' düzeyinde kaldığını değerlendirdi."
        )
    elif is_topsis_low and is_ml_high:
        uyusmazlik_var = True
        uyusmazlik_uyarisi = (
            f"UYUŞMAZLIK UYARISI: ML modeli bu mahalleyi '{ml_class}' sınıfında görürken, "
            f"TOPSIS daha alt sırada ({topsis_rank}/{total_rows}, skor: {topsis_score:.3f}) listeliyor."
        )
        topsis_gerekcesi = (
            f"TOPSIS gerekçesi: {topsis_low_drivers[0]['label']} ({topsis_low_drivers[0]['level_tr']}) "
            f"ve {topsis_low_drivers[1]['label']} ({topsis_low_drivers[1]['level_tr']}) değerleri "
            f"nedeniyle vektörel mesafe skoru düşük kaldı."
        )
        ml_gerekcesi = (
            f"ML gerekçesi: Random Forest modeli {top_ml_factors[0]['label']} "
            f"({top_ml_factors[0]['level_tr']}) ve {top_ml_factors[1]['label']} "
            f"({top_ml_factors[1]['level_tr']}) birleşimini yüksek riskli bularak '{ml_class}' "
            f"sınıfına atadı."
        )

    return {
        "mahalle_id": int(row["mahalle_id"]),
        "mahalle_adi": str(row["mahalle_adi"]),
        "bolge": str(row["bolge"]),
        "topsis_sirasi": topsis_rank,
        "topsis_skoru": topsis_score,
        "ml_tahmin_sinifi": ml_class,
        "ml_guven": ml_conf,
        "gerekce_metni": gerekce_metni,
        "uyusmazlik_var": uyusmazlik_var,
        "uyusmazlik_uyarisi": uyusmazlik_uyarisi,
        "topsis_gerekcesi": topsis_gerekcesi,
        "ml_gerekcesi": ml_gerekcesi,
    }


def analyze_region(region: str = DEFAULT_REGION) -> Tuple[pd.DataFrame, List[Dict[str, Any]]]:
    """Seçili bölgedeki mahalleleri değerlendirir ve tüm açıklamaları döndürür."""
    df = pd.read_csv(SYNTHETIC_DATASET_PATH)
    region_df = df[df["bolge"] == region].copy()
    if region_df.empty:
        raise ValueError(f"Veri setinde '{region}' bölgesi bulunamadı.")

    bundle = load_model_bundle()
    evaluated = evaluate_neighborhoods(region_df, model_bundle=bundle)
    explanations = [
        explain_neighborhood(row, evaluated, model_bundle=bundle)
        for _, row in evaluated.iterrows()
    ]
    return evaluated, explanations


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seçili bölge için TOPSIS + ML açıklamalarını ve uyuşmazlıkları yazdırır."
    )
    parser.add_argument(
        "--region",
        choices=list(REGION_PACKS.keys()),
        default=DEFAULT_REGION,
        help="Analiz edilecek bölge paketi.",
    )
    args = parser.parse_args()

    evaluated, explanations = analyze_region(args.region)
    disagreements = [e for e in explanations if e["uyusmazlik_var"]]

    print(f"=== Bölge Karar Destek Açıklamaları: {args.region} ({len(evaluated)} mahalle) ===\n")
    print("TOPSIS İlk 3 Mahalle:")
    for exp in explanations[:3]:
        print(
            f"  #{exp['topsis_sirasi']} {exp['mahalle_adi']} | "
            f"TOPSIS: {exp['topsis_skoru']:.4f} | ML: {exp['ml_tahmin_sinifi']} (%{exp['ml_guven'] * 100:.1f})"
        )
        print(f"     -> {exp['gerekce_metni']}")

    print(f"\nTespit edilen TOPSIS-ML uyuşmazlığı sayısı: {len(disagreements)}")
    if disagreements:
        print("\nÖrnek Uyuşmazlık Çıktıları (ilk 2):")
        for exp in disagreements[:2]:
            print("-" * 72)
            print(f"Mahalle : {exp['mahalle_adi']} (ID: {exp['mahalle_id']})")
            print(f"{exp['uyusmazlik_uyarisi']}")
            print(f"  * {exp['topsis_gerekcesi']}")
            print(f"  * {exp['ml_gerekcesi']}")
            print(f"  * Genel Gerekçe: {exp['gerekce_metni']}")
    else:
        print("Bu bölgede TOPSIS ve ML arasında belirgin uyuşmazlık tespit edilmedi.")


if __name__ == "__main__":
    main()
