"""AFETNET-Lite Karar Destek (TOPSIS) + Makine Öğrenmesi (Random Forest) motoru."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split

from src.config import MODELS_DIR, RF_MODEL_PATH, SYNTHETIC_DATASET_PATH

FEATURE_COLS: List[str] = [
    "nufus",
    "hasar_ihbari",
    "erisilebilirlik",
    "yasli_cocuk_orani",
    "ort_bina_yasi",
]

TARGET_COL = "oncelik_sinifi"
CLASS_ORDER: List[str] = ["Düşük", "Orta", "Yüksek", "Kritik"]

# TOPSIS kriter yönleri: True = fayda (yüksek = öncelikli), False = maliyet (düşük = öncelikli)
CRITERIA_IS_BENEFIT: Dict[str, bool] = {
    "nufus": True,
    "hasar_ihbari": True,
    "erisilebilirlik": False,
    "yasli_cocuk_orani": True,
    "ort_bina_yasi": True,
}

DEFAULT_TOPSIS_WEIGHTS: Dict[str, float] = {
    "nufus": 0.25,
    "hasar_ihbari": 0.25,
    "erisilebilirlik": 0.20,
    "yasli_cocuk_orani": 0.15,
    "ort_bina_yasi": 0.15,
}


def compute_topsis(
    df: pd.DataFrame,
    weights: Optional[Dict[str, float]] = None,
) -> pd.DataFrame:
    """
    Verilen mahalle tablosu için TOPSIS skoru (0-1) ve öncelik sırası hesaplar.
    `erisilebilirlik` maliyet (düşük = öncelikli), diğer sütunlar fayda (yüksek = öncelikli).
    """
    if df.empty:
        raise ValueError("TOPSIS hesaplaması için boş olmayan bir DataFrame gerekir.")

    w_map = weights or DEFAULT_TOPSIS_WEIGHTS
    w_vec = np.array([float(w_map[col]) for col in FEATURE_COLS], dtype=float)
    w_vec = w_vec / w_vec.sum()

    matrix = df[FEATURE_COLS].astype(float).to_numpy()
    norms = np.linalg.norm(matrix, axis=0)
    norms = np.where(norms == 0.0, 1.0, norms)
    normalized = matrix / norms
    weighted = normalized * w_vec

    ideal_best = np.zeros(len(FEATURE_COLS), dtype=float)
    ideal_worst = np.zeros(len(FEATURE_COLS), dtype=float)
    for j, col in enumerate(FEATURE_COLS):
        if CRITERIA_IS_BENEFIT[col]:
            ideal_best[j] = weighted[:, j].max()
            ideal_worst[j] = weighted[:, j].min()
        else:
            ideal_best[j] = weighted[:, j].min()
            ideal_worst[j] = weighted[:, j].max()

    dist_best = np.linalg.norm(weighted - ideal_best, axis=1)
    dist_worst = np.linalg.norm(weighted - ideal_worst, axis=1)
    denom = dist_best + dist_worst
    scores = np.where(denom == 0.0, 0.5, dist_worst / denom)

    result = df.copy()
    result["topsis_skoru"] = np.round(scores, 4)
    result["topsis_sirasi"] = (
        result["topsis_skoru"]
        .rank(ascending=False, method="min")
        .astype(int)
    )
    return result


def train_and_save_model(
    dataset_path: Path = SYNTHETIC_DATASET_PATH,
    model_path: Path = RF_MODEL_PATH,
    test_size: float = 0.20,
    random_state: int = 42,
) -> Dict[str, Any]:
    """RandomForestClassifier modelini eğitir, metrikleri hesaplar ve joblib olarak kaydeder."""
    df = pd.read_csv(dataset_path)
    X = df[FEATURE_COLS]
    y = df[TARGET_COL]

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=random_state,
        stratify=y,
    )

    model = RandomForestClassifier(
        n_estimators=250,
        max_depth=12,
        min_samples_leaf=1,
        class_weight={"Düşük": 1.0, "Orta": 1.0, "Yüksek": 1.1, "Kritik": 2.4},
        random_state=random_state,
    )
    model.fit(X_train, y_train)

    y_pred = model.predict(X_test)
    acc = float(accuracy_score(y_test, y_pred))
    report_str = classification_report(
        y_test, y_pred, labels=CLASS_ORDER, zero_division=0
    )
    report_dict = classification_report(
        y_test, y_pred, labels=CLASS_ORDER, output_dict=True, zero_division=0
    )
    cm = confusion_matrix(y_test, y_pred, labels=CLASS_ORDER)
    feature_importances = {
        col: round(float(imp), 4)
        for col, imp in zip(FEATURE_COLS, model.feature_importances_)
    }

    bundle: Dict[str, Any] = {
        "model": model,
        "feature_cols": FEATURE_COLS,
        "classes": list(model.classes_),
        "class_order": CLASS_ORDER,
        "metrics": {
            "accuracy": round(acc, 4),
            "classification_report_str": report_str,
            "classification_report": report_dict,
            "confusion_matrix": cm.tolist(),
            "confusion_matrix_labels": CLASS_ORDER,
            "feature_importances": feature_importances,
            "train_size": int(len(X_train)),
            "test_size": int(len(X_test)),
        },
    }

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, model_path)
    return bundle


def load_model_bundle(model_path: Path = RF_MODEL_PATH) -> Dict[str, Any]:
    """Kaydedilmiş Random Forest modelini ve metrik paketini yükler."""
    path = Path(model_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Model dosyası bulunamadı: {path}. Önce 'python -m src.decision_engine' çalıştırın."
        )
    return joblib.load(path)


def evaluate_neighborhoods(
    df: pd.DataFrame,
    model_bundle: Optional[Dict[str, Any]] = None,
    weights: Optional[Dict[str, float]] = None,
) -> pd.DataFrame:
    """
    Seçili veya yeni mahalleler için TOPSIS sonucu ile Random Forest tahminini
    (tahmin edilen sınıf, güven skoru ve sınıf olasılıkları) yan yana döndürür.
    """
    bundle = model_bundle if model_bundle is not None else load_model_bundle()
    model: RandomForestClassifier = bundle["model"]
    feature_cols: List[str] = bundle["feature_cols"]
    model_classes: List[str] = list(model.classes_)

    evaluated = compute_topsis(df, weights=weights)
    X = evaluated[feature_cols]
    preds = model.predict(X)
    probas = model.predict_proba(X)

    evaluated["ml_tahmin_sinifi"] = preds
    evaluated["ml_guven"] = np.round(probas.max(axis=1), 4)

    for idx, cls_name in enumerate(model_classes):
        evaluated[f"ml_olasilik_{cls_name}"] = np.round(probas[:, idx], 4)

    return evaluated.sort_values("topsis_sirasi").reset_index(drop=True)


def main() -> None:
    bundle = train_and_save_model()
    metrics = bundle["metrics"]

    print(f"Model kaydedildi: {RF_MODEL_PATH}")
    print(f"Eğitim / Test bölünmesi: {metrics['train_size']} / {metrics['test_size']}")
    print(f"Doğruluk Oranı (Accuracy): {metrics['accuracy']:.4f} ({metrics['accuracy'] * 100:.2f}%)\n")

    print("Sınıflandırma Raporu:")
    print(metrics["classification_report_str"])

    labels = metrics["confusion_matrix_labels"]
    cm_df = pd.DataFrame(
        metrics["confusion_matrix"],
        index=[f"Gerçek:{c}" for c in labels],
        columns=[f"Tahmin:{c}" for c in labels],
    )
    print("Karışıklık Matrisi (Confusion Matrix):")
    print(cm_df.to_string())

    print("\nÖzellik Önemleri (Feature Importances):")
    sorted_imp = sorted(
        metrics["feature_importances"].items(), key=lambda kv: kv[1], reverse=True
    )
    for feat, imp in sorted_imp:
        print(f"  {feat:20s}: {imp:.4f}")


if __name__ == "__main__":
    main()
