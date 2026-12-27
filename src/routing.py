"""Çevrimdışı bölge paketleri için graf yükleme, kapalı kenar yönetimi ve A* / Dijkstra rota modülü."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

import networkx as nx
import osmnx as ox

from src.config import DEFAULT_REGION, REGION_PACKS, get_region_config

EdgeId = Union[Tuple[int, int, int], Tuple[int, int]]


def _resolve_graph_path(
    region: str = DEFAULT_REGION,
    graph_path: Optional[Path] = None,
) -> Path:
    if graph_path is not None:
        return Path(graph_path)
    return Path(get_region_config(region)["graphml_path"])


def _resolve_closed_edges_path(
    region: str = DEFAULT_REGION,
    path: Optional[Path] = None,
) -> Path:
    if path is not None:
        return Path(path)
    return Path(get_region_config(region)["closed_edges_path"])


def load_graph(
    region: str = DEFAULT_REGION,
    graph_path: Optional[Path] = None,
) -> nx.MultiDiGraph:
    """Seçilen bölge paketinin GraphML dosyasını diskten yükler."""
    path = _resolve_graph_path(region=region, graph_path=graph_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Graf dosyası bulunamadı: {path}. "
            f"Önce 'python -m src.osm_fetch --region {region}' çalıştırın."
        )
    return ox.load_graphml(filepath=path)


def _normalize_edge(edge: Sequence[Any]) -> Tuple[int, int, Optional[int]]:
    if len(edge) == 3:
        return int(edge[0]), int(edge[1]), int(edge[2])
    if len(edge) == 2:
        return int(edge[0]), int(edge[1]), None
    raise ValueError(f"Geçersiz kenar formatı: {edge}. (u, v) veya (u, v, key) bekleniyor.")


def load_closed_edges(
    region: str = DEFAULT_REGION,
    path: Optional[Path] = None,
) -> List[Tuple[int, int, Optional[int]]]:
    """Seçilen bölgenin kapalı kenar listesini JSON dosyasından okur."""
    file_path = _resolve_closed_edges_path(region=region, path=path)
    if not file_path.exists():
        return []
    with file_path.open("r", encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, list):
        raise ValueError("Kapalı kenarlar JSON dosyası bir liste içermelidir.")
    return [_normalize_edge(item) for item in raw]


def save_closed_edges(
    closed_edges: Iterable[Sequence[Any]],
    region: str = DEFAULT_REGION,
    path: Optional[Path] = None,
) -> Path:
    """Seçilen bölgenin kapalı kenar listesini JSON dosyasına kaydeder."""
    file_path = _resolve_closed_edges_path(region=region, path=path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    normalized = [_normalize_edge(e) for e in closed_edges]
    serializable = [
        [u, v, k] if k is not None else [u, v]
        for u, v, k in normalized
    ]
    with file_path.open("w", encoding="utf-8") as f:
        json.dump(serializable, f, ensure_ascii=False, indent=2)
    return file_path


def add_closed_edge(
    u: int,
    v: int,
    key: Optional[int] = 0,
    region: str = DEFAULT_REGION,
    path: Optional[Path] = None,
) -> List[Tuple[int, int, Optional[int]]]:
    """Bir kenarı seçilen bölgenin kapalı kenarlar JSON dosyasına ekler."""
    closed = load_closed_edges(region=region, path=path)
    target = (int(u), int(v), int(key) if key is not None else None)
    if target not in closed:
        closed.append(target)
        save_closed_edges(closed, region=region, path=path)
    return closed


def remove_closed_edge(
    u: int,
    v: int,
    key: Optional[int] = 0,
    region: str = DEFAULT_REGION,
    path: Optional[Path] = None,
) -> List[Tuple[int, int, Optional[int]]]:
    """Bir kenarı seçilen bölgenin kapalı kenarlar JSON dosyasından çıkarır."""
    target = (int(u), int(v), int(key) if key is not None else None)
    closed = [e for e in load_closed_edges(region=region, path=path) if e != target]
    save_closed_edges(closed, region=region, path=path)
    return closed


def apply_closed_edges(
    graph: nx.MultiDiGraph,
    closed_edges: Iterable[Sequence[Any]],
) -> nx.MultiDiGraph:
    """Kapalı kenarları çıkarılmış yeni bir graf kopyası döndürür."""
    g_copy = graph.copy()
    for edge in closed_edges:
        u, v, k = _normalize_edge(edge)
        if k is not None:
            if g_copy.has_edge(u, v, k):
                g_copy.remove_edge(u, v, k)
        else:
            while g_copy.has_edge(u, v):
                first_key = next(iter(g_copy[u][v].keys()))
                g_copy.remove_edge(u, v, first_key)
    return g_copy


def haversine_distance_m(graph: nx.MultiDiGraph, u: int, v: int) -> float:
    """İki düğüm arasındaki kuş uçuşu (Haversine) mesafesini metre cinsinden döndürür."""
    lat1 = float(graph.nodes[u]["y"])
    lon1 = float(graph.nodes[u]["x"])
    lat2 = float(graph.nodes[v]["y"])
    lon2 = float(graph.nodes[v]["x"])

    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


MAIN_ROAD_TYPES = {
    "motorway",
    "motorway_link",
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
}
MAIN_ROAD_FACTOR = 0.85
SIDE_STREET_FACTOR = 1.25


def _edge_road_factor(data: Dict[str, Any], prefer_main_roads: bool) -> float:
    """Ana cadde önceliği açıkken ana yollara 0.85, ara sokaklara 1.25 çarpanı uygular."""
    if not prefer_main_roads:
        return 1.0
    hw = data.get("highway", "")
    if isinstance(hw, list):
        is_main = any(str(h) in MAIN_ROAD_TYPES for h in hw)
    else:
        is_main = str(hw) in MAIN_ROAD_TYPES
    return MAIN_ROAD_FACTOR if is_main else SIDE_STREET_FACTOR


def _min_edge_weight(
    graph: nx.MultiDiGraph,
    u: int,
    v: int,
    weight: str,
    prefer_main_roads: bool = False,
) -> Tuple[int, float]:
    """MultiDiGraph üzerinde u->v arasındaki en düşük maliyetli kenarı ve gerçek uzunluğunu seçer."""
    edges_data = graph.get_edge_data(u, v)
    best_key = min(
        edges_data,
        key=lambda k: float(edges_data[k].get(weight, 1.0))
        * _edge_road_factor(edges_data[k], prefer_main_roads),
    )
    return best_key, float(edges_data[best_key].get(weight, 1.0))


def _to_simple_digraph(
    graph: nx.MultiDiGraph,
    weight: str = "length",
    prefer_main_roads: bool = True,
) -> nx.DiGraph:
    """MultiDiGraph'ı en düşük ağırlıklı kenarları koruyarak DiGraph'a dönüştürür."""
    simple = nx.DiGraph()
    simple.add_nodes_from(graph.nodes(data=True))
    for u, v, data in graph.edges(data=True):
        raw_w = float(data.get(weight, 1.0))
        eff_w = raw_w * _edge_road_factor(data, prefer_main_roads)
        if simple.has_edge(u, v):
            if eff_w < simple[u][v]["_eff_weight"]:
                simple[u][v]["_eff_weight"] = eff_w
        else:
            simple.add_edge(u, v, _eff_weight=eff_w)
    return simple


def compute_route(
    graph: nx.MultiDiGraph,
    source: int,
    target: int,
    algorithm: str = "astar",
    weight: str = "length",
    closed_edges: Optional[Iterable[Sequence[Any]]] = None,
    prefer_main_roads: bool = True,
) -> Dict[str, Any]:
    """A* veya Dijkstra algoritması ile iki düğüm arasında en kısa rotayı hesaplar."""
    algo = algorithm.lower().strip()
    if algo not in {"astar", "a*", "dijkstra"}:
        raise ValueError(
            f"Desteklenmeyen algoritma: {algorithm}. 'astar' veya 'dijkstra' kullanın."
        )

    active_graph = apply_closed_edges(graph, closed_edges) if closed_edges else graph
    if source not in active_graph or target not in active_graph:
        raise nx.NodeNotFound(f"Kaynak ({source}) veya hedef ({target}) düğümü grafta yok.")

    simple_graph = _to_simple_digraph(
        active_graph, weight=weight, prefer_main_roads=prefer_main_roads
    )
    heuristic_scale = MAIN_ROAD_FACTOR if prefer_main_roads else 1.0

    if algo in {"astar", "a*"}:
        nodes = nx.astar_path(
            simple_graph,
            source,
            target,
            heuristic=lambda u, v: haversine_distance_m(simple_graph, u, v) * heuristic_scale,
            weight="_eff_weight",
        )
        algo_name = "astar"
    else:
        nodes = nx.dijkstra_path(simple_graph, source, target, weight="_eff_weight")
        algo_name = "dijkstra"

    edges: List[Tuple[int, int, int]] = []
    total_length_m = 0.0
    for u, v in zip(nodes[:-1], nodes[1:]):
        best_key, edge_len = _min_edge_weight(
            active_graph, u, v, weight, prefer_main_roads=prefer_main_roads
        )
        edges.append((u, v, best_key))
        total_length_m += edge_len

    return {
        "algorithm": algo_name,
        "prefer_main_roads": prefer_main_roads,
        "source": source,
        "target": target,
        "nodes": nodes,
        "edges": edges,
        "hop_count": max(0, len(nodes) - 1),
        "total_length_m": round(total_length_m, 2),
    }


def _pick_sample_nodes(graph: nx.MultiDiGraph) -> Tuple[int, int]:
    """En büyük güçlü bağlı bileşenden örnek kaynak ve hedef düğüm seçer."""
    largest_scc = max(nx.strongly_connected_components(graph), key=len)
    nodes = sorted(largest_scc)
    if len(nodes) < 2:
        raise RuntimeError("Rota testi için yeterli bağlı düğüm bulunamadı.")
    return nodes[0], nodes[len(nodes) // 2]


def _test_region(region: str) -> None:
    cfg = get_region_config(region)
    graph = load_graph(region=region)
    closed_edges = load_closed_edges(region=region)
    source, target = _pick_sample_nodes(graph)

    print(f"=== Bölge: {region} ({cfg['query']}) ===")
    print(f"  GraphML       : {cfg['graphml_path']}")
    print(f"  Kapalı JSON   : {cfg['closed_edges_path']} (kayıt: {len(closed_edges)})")
    print(f"  Boyut         : {graph.number_of_nodes()} düğüm, {graph.number_of_edges()} kenar")
    print(f"  Örnek rota    : {source} -> {target}")

    for algo in ("astar", "dijkstra"):
        result = compute_route(
            graph,
            source=source,
            target=target,
            algorithm=algo,
            closed_edges=closed_edges,
        )
        print(
            f"  [{result['algorithm'].upper():8s}] "
            f"mesafe: {result['total_length_m']:.2f} m | "
            f"adım: {result['hop_count']}"
        )
    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="AFETNET-Lite bölge paketleri için örnek rota testi çalıştırır."
    )
    parser.add_argument(
        "--region",
        choices=list(REGION_PACKS.keys()),
        default=None,
        help="Sadece belirtilen bölgeyi test et (boş bırakılırsa tüm bölgeler test edilir).",
    )
    args = parser.parse_args()

    regions = [args.region] if args.region else list(REGION_PACKS.keys())
    for region in regions:
        _test_region(region)


if __name__ == "__main__":
    main()
