"""AFETNET-Lite proje yapılandırma ve çevrimdışı bölge paketi ayarları (Python & PyInstaller uyumlu)."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Dict

IS_FROZEN = bool(getattr(sys, "frozen", False))

# Salt okunur paket verileri (PyInstaller _MEIPASS veya proje kökü)
BUNDLE_DIR = (
    Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    if IS_FROZEN
    else Path(__file__).resolve().parent.parent
)
# Yazılabilir çalışma dizini (.exe yanında veya proje kökü)
RUNTIME_DIR = (
    Path(sys.executable).resolve().parent
    if IS_FROZEN
    else Path(__file__).resolve().parent.parent
)

BASE_DIR = BUNDLE_DIR
DATA_DIR = BUNDLE_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
MODELS_DIR = DATA_DIR / "models"

# Yazılabilir klasörler (.exe dizininde otomatik oluşturulur)
WRITABLE_DATA_DIR = RUNTIME_DIR / "data"
WRITABLE_PROCESSED_DIR = WRITABLE_DATA_DIR / "processed"
EXPORTS_DIR = WRITABLE_DATA_DIR / "exports"
CACHE_DIR = WRITABLE_DATA_DIR / "cache"

SYNTHETIC_DATASET_PATH = PROCESSED_DATA_DIR / "mahalle_sentetik.csv"
RF_MODEL_PATH = MODELS_DIR / "rf_priority_model.joblib"
EARTHQUAKES_CACHE_PATH = CACHE_DIR / "last_earthquakes.json"

DEFAULT_REGION = "yakutiye_erzurum"
NETWORK_RADIUS_M = 1500
NETWORK_TYPE = "drive"
SIMPLIFY_GRAPH = True

REGION_PACKS: Dict[str, Dict[str, Any]] = {
    "yakutiye_erzurum": {
        "query": "Yakutiye, Erzurum, Türkiye",
        "fallback_center": (39.9086, 41.2769),
        "radius_m": NETWORK_RADIUS_M,
        "network_type": NETWORK_TYPE,
        "simplify": SIMPLIFY_GRAPH,
        "graphml_path": RAW_DATA_DIR / "yakutiye_erzurum.graphml",
        "basemap_png_path": RAW_DATA_DIR / "yakutiye_erzurum_basemap.png",
        "basemap_meta_path": RAW_DATA_DIR / "yakutiye_erzurum_basemap.json",
        "labels_path": RAW_DATA_DIR / "yakutiye_erzurum_labels.json",
        "closed_edges_path": WRITABLE_PROCESSED_DIR / "yakutiye_erzurum_closed_edges.json",
    },
    "palandoken_erzurum": {
        "query": "Yenişehir, Palandöken, Erzurum, Türkiye",
        "fallback_center": (39.8825, 41.2725),
        "radius_m": NETWORK_RADIUS_M,
        "network_type": NETWORK_TYPE,
        "simplify": SIMPLIFY_GRAPH,
        "graphml_path": RAW_DATA_DIR / "palandoken_erzurum.graphml",
        "basemap_png_path": RAW_DATA_DIR / "palandoken_erzurum_basemap.png",
        "basemap_meta_path": RAW_DATA_DIR / "palandoken_erzurum_basemap.json",
        "labels_path": RAW_DATA_DIR / "palandoken_erzurum_labels.json",
        "closed_edges_path": WRITABLE_PROCESSED_DIR / "palandoken_erzurum_closed_edges.json",
    },
    "aziziye_erzurum": {
        "query": "Dadaşkent, Aziziye, Erzurum, Türkiye",
        "fallback_center": (39.9165, 41.1780),
        "radius_m": NETWORK_RADIUS_M,
        "network_type": NETWORK_TYPE,
        "simplify": SIMPLIFY_GRAPH,
        "graphml_path": RAW_DATA_DIR / "aziziye_erzurum.graphml",
        "basemap_png_path": RAW_DATA_DIR / "aziziye_erzurum_basemap.png",
        "basemap_meta_path": RAW_DATA_DIR / "aziziye_erzurum_basemap.json",
        "labels_path": RAW_DATA_DIR / "aziziye_erzurum_labels.json",
        "closed_edges_path": WRITABLE_PROCESSED_DIR / "aziziye_erzurum_closed_edges.json",
    },
}


def get_region_config(region: str = DEFAULT_REGION) -> Dict[str, Any]:
    """Verilen bölge anahtarına göre paket yapılandırmasını döndürür."""
    if region not in REGION_PACKS:
        valid = ", ".join(REGION_PACKS.keys())
        raise ValueError(f"Bilinmeyen bölge paketi: '{region}'. Geçerli paketler: {valid}")
    return REGION_PACKS[region]


# Geriye dönük uyumluluk için varsayılan bölge sabitleri
PLACE_QUERY = REGION_PACKS[DEFAULT_REGION]["query"]
DEFAULT_CENTER = REGION_PACKS[DEFAULT_REGION]["fallback_center"]
GRAPHML_PATH = REGION_PACKS[DEFAULT_REGION]["graphml_path"]
CLOSED_EDGES_PATH = REGION_PACKS[DEFAULT_REGION]["closed_edges_path"]
