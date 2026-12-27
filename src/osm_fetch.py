"""Çevrimdışı bölge paketleri için OSM yol ağları, koyu harita altlığı ve etiketleri indirir."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import contextily as cx
import networkx as nx
import osmnx as ox
from PIL import Image
from pyproj import Transformer

from src.config import RAW_DATA_DIR, REGION_PACKS, get_region_config

HIGHWAY_PRIORITY = {
    "trunk": 4,
    "trunk_link": 3,
    "primary": 4,
    "primary_link": 3,
    "secondary": 3,
    "tertiary": 2,
}


def _graph_bounds(graph: nx.MultiDiGraph, pad_ratio: float = 0.05) -> Tuple[float, float, float, float]:
    """Grafın (west, south, east, north) lon/lat sınırlarını hafif payla döndürür."""
    xs = [float(d["x"]) for _, d in graph.nodes(data=True)]
    ys = [float(d["y"]) for _, d in graph.nodes(data=True)]
    west, east = min(xs), max(xs)
    south, north = min(ys), max(ys)
    dx = (east - west) * pad_ratio
    dy = (north - south) * pad_ratio
    return west - dx, south - dy, east + dx, north + dy


def fetch_region_basemap(region: str, graph: nx.MultiDiGraph) -> Tuple[Path, Path]:
    """API anahtarı istemeyen Esri.WorldStreetMap sokak haritası altlığını PNG + JSON kaydeder."""
    cfg = get_region_config(region)
    png_path: Path = cfg["basemap_png_path"]
    meta_path: Path = cfg["basemap_meta_path"]
    png_path.parent.mkdir(parents=True, exist_ok=True)

    west, south, east, north = _graph_bounds(graph, pad_ratio=0.06)
    print(f"[{region}] Esri.WorldStreetMap harita altlığı indiriliyor (zoom=15)...")

    # API anahtarı gerektirmeyen gerçek sokak haritası (Esri World Street Map)
    tile_url = (
        "https://server.arcgisonline.com/ArcGIS/rest/services/"
        "World_Street_Map/MapServer/tile/{z}/{y}/{x}"
    )
    img, ext_merc = cx.bounds2img(
        west,
        south,
        east,
        north,
        ll=True,
        source=tile_url,
        zoom=15,
    )
    # ext_merc = (west_m, east_m, south_m, north_m) EPSG:3857
    transformer = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    lon_min, lat_min = transformer.transform(ext_merc[0], ext_merc[2])
    lon_max, lat_max = transformer.transform(ext_merc[1], ext_merc[3])

    pil_img = Image.fromarray(img).convert("RGB")
    pil_img.save(png_path, format="PNG", optimize=True)

    meta = {
        "region": region,
        "provider": "Esri.WorldStreetMap",
        "crs": "EPSG:4326",
        "extent": [round(lon_min, 7), round(lon_max, 7), round(lat_min, 7), round(lat_max, 7)],
        "extent_3857": [round(float(v), 3) for v in ext_merc],
        "width": int(pil_img.width),
        "height": int(pil_img.height),
    }
    with meta_path.open("w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(
        f"[{region}] Harita altlığı kaydedildi: {png_path} "
        f"({pil_img.width}x{pil_img.height} px, {png_path.stat().st_size // 1024} KB)"
    )
    return png_path, meta_path


def _extract_poi_candidates(
    region: str, west: float, south: float, east: float, north: float
) -> List[Dict[str, Any]]:
    """Hastane, meydan, üniversite ve mahalle adlarını OSM'den toplar."""
    candidates: List[Dict[str, Any]] = []
    tags = {
        "amenity": ["hospital", "university", "townhall"],
        "place": ["neighbourhood", "suburb", "quarter", "square"],
    }
    try:
        # osmnx 1.9.x signature: features_from_bbox(north, south, east, west, tags)
        gdf = ox.features_from_bbox(north, south, east, west, tags=tags)
    except Exception as exc:
        print(f"[{region}] POI sorgusu atlandı ({exc}); cadde etiketleri kullanılacak.")
        return candidates

    if gdf is None or gdf.empty:
        return candidates

    for _, row in gdf.iterrows():
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        clean_name = name.strip()
        if len(clean_name) > 34:
            clean_name = clean_name[:31].rstrip() + "..."

        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        pt = geom.centroid
        lon, lat = float(pt.x), float(pt.y)
        if not (west <= lon <= east and south <= lat <= north):
            continue

        amenity = row.get("amenity")
        place = row.get("place")
        if amenity == "hospital":
            kind, score = "hastane", 100.0
        elif amenity == "university":
            kind, score = "kurum", 92.0
        elif place == "square":
            kind, score = "meydan", 90.0
        elif place in {"suburb", "quarter", "neighbourhood"}:
            kind, score = "mahalle", 80.0
        else:
            kind, score = "nokta", 70.0

        candidates.append(
            {"name": clean_name, "lon": lon, "lat": lat, "kind": kind, "score": score}
        )
    return candidates


def _extract_street_candidates(graph: nx.MultiDiGraph) -> List[Dict[str, Any]]:
    """Graf içindeki önemli ana cadde/bulvar isim ve orta noktalarını çıkarır."""
    grouped: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"lons": [], "lats": [], "total_len": 0.0, "prio": 1}
    )

    for u, v, data in graph.edges(data=True):
        raw_name = data.get("name")
        if not raw_name:
            continue
        name = raw_name[0] if isinstance(raw_name, list) else str(raw_name)
        name = name.strip()
        if not name or name.lower() in {"nan", "none"}:
            continue

        hw = data.get("highway", "")
        hw_str = hw[0] if isinstance(hw, list) else str(hw)
        prio = HIGHWAY_PRIORITY.get(hw_str, 1)
        if prio < 2 and "bulvar" not in name.lower() and "cadde" not in name.lower():
            continue

        x1, y1 = float(graph.nodes[u]["x"]), float(graph.nodes[u]["y"])
        x2, y2 = float(graph.nodes[v]["x"]), float(graph.nodes[v]["y"])
        length = float(data.get("length", 10.0))

        entry = grouped[name]
        entry["lons"].append((x1 + x2) * 0.5)
        entry["lats"].append((y1 + y2) * 0.5)
        entry["total_len"] += length
        entry["prio"] = max(entry["prio"], prio)

    candidates: List[Dict[str, Any]] = []
    for name, info in grouped.items():
        lons = sorted(info["lons"])
        lats = sorted(info["lats"])
        mid = len(lons) // 2
        clean_name = name if len(name) <= 30 else name[:27].rstrip() + "..."
        score = info["prio"] * 18.0 + min(info["total_len"] / 80.0, 25.0)
        candidates.append(
            {
                "name": clean_name,
                "lon": float(lons[mid]),
                "lat": float(lats[mid]),
                "kind": "cadde",
                "score": score,
            }
        )
    return candidates


def _select_non_overlapping_labels(
    candidates: List[Dict[str, Any]],
    max_labels: int = 14,
    min_dist_deg: float = 0.0040,
) -> List[Dict[str, Any]]:
    """En yüksek öncelikli, birbirine binmeyen en fazla 12-15 etiketi seçer."""
    sorted_cands = sorted(candidates, key=lambda c: c["score"], reverse=True)
    selected: List[Dict[str, Any]] = []
    seen_names = set()

    for threshold in (min_dist_deg, min_dist_deg * 0.72):
        for cand in sorted_cands:
            if len(selected) >= max_labels:
                break
            key = cand["name"].lower()
            if key in seen_names:
                continue
            too_close = False
            for existing in selected:
                d = math.hypot(cand["lon"] - existing["lon"], cand["lat"] - existing["lat"])
                if d < threshold:
                    too_close = True
                    break
            if not too_close:
                seen_names.add(key)
                selected.append(
                    {
                        "name": cand["name"],
                        "lon": round(cand["lon"], 6),
                        "lat": round(cand["lat"], 6),
                        "kind": cand["kind"],
                    }
                )
        if len(selected) >= 12:
            break

    return selected


def fetch_region_labels(region: str, graph: nx.MultiDiGraph) -> Path:
    """Bölge için seçilmiş ana cadde + önemli nokta etiketlerini JSON olarak kaydeder."""
    cfg = get_region_config(region)
    labels_path: Path = cfg["labels_path"]
    labels_path.parent.mkdir(parents=True, exist_ok=True)

    west, south, east, north = _graph_bounds(graph, pad_ratio=0.0)
    poi_cands = _extract_poi_candidates(region, west, south, east, north)
    street_cands = _extract_street_candidates(graph)

    # En fazla 6 POI + kalanı ana cadde olacak şekilde dengeli seçim
    selected_pois = _select_non_overlapping_labels(poi_cands, max_labels=6, min_dist_deg=0.0042)
    combined = [
        {**p, "score": 200.0} for p in selected_pois
    ] + street_cands
    labels = _select_non_overlapping_labels(combined, max_labels=14, min_dist_deg=0.0038)

    with labels_path.open("w", encoding="utf-8") as f:
        json.dump(labels, f, ensure_ascii=False, indent=2)

    print(f"[{region}] Etiketler kaydedildi: {labels_path} ({len(labels)} etiket)")
    return labels_path


def fetch_region_network(
    region: str, force_graph: bool = False, force_labels: bool = False
) -> Path:
    """Belirtilen bölge paketinin OSM yol ağını, harita altlığını ve etiketlerini indirir."""
    cfg = get_region_config(region)
    output_path: Path = cfg["graphml_path"]
    labels_path: Path = cfg["labels_path"]
    query: str = cfg["query"]
    dist: int = cfg["radius_m"]
    network_type: str = cfg["network_type"]
    simplify: bool = cfg["simplify"]
    fallback_center = cfg["fallback_center"]

    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if output_path.exists() and not force_graph:
        print(f"[{region}] Mevcut GraphML yüklendi: {output_path}")
        graph = ox.load_graphml(filepath=output_path)
    else:
        print(f"[{region}] '{query}' için {dist} m yarıçaplı '{network_type}' ağı indiriliyor...")
        try:
            graph = ox.graph_from_address(
                query,
                dist=dist,
                network_type=network_type,
                simplify=simplify,
            )
        except Exception as exc:
            print(
                f"[{region}] Adres araması başarısız oldu ({exc}). "
                f"Yedek koordinat {fallback_center} ile yeniden deneniyor..."
            )
            graph = ox.graph_from_point(
                fallback_center,
                dist=dist,
                network_type=network_type,
                simplify=simplify,
            )
        ox.save_graphml(graph, filepath=output_path)
        print(
            f"[{region}] Kaydedildi: {output_path} "
            f"(düğüm: {graph.number_of_nodes()}, kenar: {graph.number_of_edges()})"
        )

    fetch_region_basemap(region, graph)
    if labels_path.exists() and not force_labels:
        print(f"[{region}] Mevcut etiket dosyası korundu: {labels_path}")
    else:
        fetch_region_labels(region, graph)
    return output_path


def fetch_all_regions(force_graph: bool = False, force_labels: bool = False) -> Dict[str, Path]:
    """Tanımlı tüm bölge paketlerinin ağ, altlık ve etiket dosyalarını indirip kaydeder."""
    results: Dict[str, Path] = {}
    for region in REGION_PACKS:
        results[region] = fetch_region_network(
            region, force_graph=force_graph, force_labels=force_labels
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="AFETNET-Lite çevrimdışı bölge paketlerini, harita altlıklarını ve etiketlerini indirir."
    )
    parser.add_argument(
        "--region",
        choices=list(REGION_PACKS.keys()),
        default=None,
        help="Sadece belirtilen bölgeyi indir (boş bırakılırsa tüm bölgeler indirilir).",
    )
    parser.add_argument(
        "--force-graph",
        action="store_true",
        help="Mevcut GraphML dosyalarını da yeniden indir.",
    )
    parser.add_argument(
        "--force-labels",
        action="store_true",
        help="Mevcut etiket dosyalarını da yeniden indir.",
    )
    args = parser.parse_args()

    if args.region:
        fetch_region_network(
            args.region, force_graph=args.force_graph, force_labels=args.force_labels
        )
    else:
        fetch_all_regions(force_graph=args.force_graph, force_labels=args.force_labels)


if __name__ == "__main__":
    main()
