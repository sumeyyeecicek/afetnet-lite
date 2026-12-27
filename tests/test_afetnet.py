"""AFETNET-Lite otomatik doğrulama paketi (pytest).

Çalıştırma:
    .venv\\Scripts\\python.exe -m pytest -v
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import urllib.error
import urllib.request

import networkx as nx
import pandas as pd
import pytest

from src.config import REGION_PACKS, SYNTHETIC_DATASET_PATH
from src.decision_engine import evaluate_neighborhoods, load_model_bundle
from src.explain import explain_neighborhood
from src.lan_server import DEFAULT_TEAM_PIN, LanCommandServer
from src.routing import compute_route, load_graph


# ----------------------------------------------------------------------
# 1. Çevrimdışı Yol Ağı & Rotalama Testleri (3 Erzurum Merkez İlçesi)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("region", list(REGION_PACKS.keys()))
@pytest.mark.parametrize("algorithm", ["astar", "dijkstra"])
@pytest.mark.parametrize("prefer_main_roads", [True, False])
def test_offline_routing_all_erzurum_districts(
    region: str, algorithm: str, prefer_main_roads: bool
) -> None:
    graph = load_graph(region)
    assert graph.number_of_nodes() >= 700
    assert graph.number_of_edges() >= 1800

    scc = sorted(max(nx.strongly_connected_components(graph), key=len))
    route = compute_route(
        graph,
        source=scc[5],
        target=scc[-5],
        algorithm=algorithm,
        closed_edges=[],
        prefer_main_roads=prefer_main_roads,
    )
    assert route["total_length_m"] > 0
    assert len(route["nodes"]) >= 2


def test_closed_edge_detour_and_isolation() -> None:
    graph = load_graph("yakutiye_erzurum")
    scc = sorted(max(nx.strongly_connected_components(graph), key=len))
    src, dst = scc[10], scc[80]

    base = compute_route(graph, src, dst, algorithm="astar", closed_edges=[])
    assert len(base["nodes"]) >= 3

    # İlk kenarı kapatınca alternatif rota hesaplanabilmeli
    u, v = base["nodes"][0], base["nodes"][1]
    closed = [(u, v, int(k)) for k in graph[u][v].keys()]
    detour = compute_route(graph, src, dst, algorithm="astar", closed_edges=closed)
    assert detour["total_length_m"] >= base["total_length_m"]

    # Hedefin tüm giriş kenarlarını kapatınca NetworkXNoPath fırlatmalı
    all_in = [(pu, dst, int(k)) for pu, _, k in graph.in_edges(dst, keys=True)]
    with pytest.raises(nx.NetworkXNoPath):
        compute_route(graph, src, dst, algorithm="astar", closed_edges=all_in)


# ----------------------------------------------------------------------
# 2. Karar Destek (TOPSIS + Random Forest + Uyuşmazlık Açıklaması)
# ----------------------------------------------------------------------
def test_decision_engine_and_explain_metrics() -> None:
    bundle = load_model_bundle()
    metrics = bundle["metrics"]
    assert metrics["accuracy"] >= 0.80
    assert metrics["classification_report"]["Kritik"]["f1-score"] >= 0.70
    assert bundle["model"].random_state == 42

    fi = metrics["feature_importances"]
    assert set(fi.keys()) == {
        "nufus",
        "hasar_ihbari",
        "erisilebilirlik",
        "yasli_cocuk_orani",
        "ort_bina_yasi",
    }
    assert abs(sum(fi.values()) - 1.0) < 1e-4

    df = pd.read_csv(SYNTHETIC_DATASET_PATH)
    assert len(df) == 600
    assert set(df["bolge"].unique()) == set(REGION_PACKS.keys())

    yak = df[df["bolge"] == "yakutiye_erzurum"].copy()
    ev = evaluate_neighborhoods(yak, model_bundle=bundle)
    assert len(ev) == 200
    exps = [
        explain_neighborhood(row, ev, model_bundle=bundle, top_k_rank=3)
        for _, row in ev.iterrows()
    ]
    disagreements = [e for e in exps if e["uyusmazlik_var"]]
    assert len(disagreements) >= 1
    assert all(e["gerekce_metni"] for e in exps)


# ----------------------------------------------------------------------
# 3. İnternetsiz Yerel Ağ (LAN) Sunucusu & PIN / Konum Koruması
# ----------------------------------------------------------------------
def _http_req(port: int, method: str, path: str, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def test_lan_server_endpoints_and_guards() -> None:
    actions = []
    state = {
        "region": "yakutiye_erzurum",
        "region_display": "Yakutiye / Erzurum",
        "teams": {"AFAD-AK-01": None, "UMKE-01": 100},
        "team_statuses": {"AFAD-AK-01": "Müsait", "UMKE-01": "Yolda"},
        "closed_count": 0,
        "safe_zones": [{"name": "Toplanma Alanı 1"}],
        "locations": [{"name": "Kongre Caddesi", "lat": 39.905, "lon": 41.271}],
        "unreachable_teams": [],
        "has_unreachable_route": False,
        "incidents": [],
        "assignments": [],
        "support_assignments": [],
    }
    srv = LanCommandServer(lambda: state, lambda a: actions.append(a), port=18080)
    try:
        port = srv.start()
    except (OSError, RuntimeError) as exc:
        pytest.skip(f"Yerel soket bağlama bu ortamda kısıtlı: {exc}")

    try:
        assert srv._httpd.server_address[0] == "0.0.0.0"

        assert _http_req(port, "GET", "/")[0] == 200
        code_ekip, html_ekip = _http_req(port, "GET", "/ekip")
        assert code_ekip == 200 and "unplacedWarn" in html_ekip and "Rota Özeti" in html_ekip and "escHtml" in html_ekip
        code_gon, html_gon = _http_req(port, "GET", "/gonullu")
        assert code_gon == 200 and "Kapalı Yol / Çökme Bildir" in html_gon and "escHtml" in html_gon

        # PIN doğrulaması
        assert _http_req(port, "POST", "/api/verify_pin", {"pin": "0000"})[0] == 403
        assert _http_req(port, "POST", "/api/verify_pin", {"pin": DEFAULT_TEAM_PIN})[0] == 200

        # PIN'siz istek -> 403
        assert _http_req(port, "POST", "/api/team_status", {"team": "UMKE-01", "status": "Yolda"})[0] == 403

        # Konumsuz ekip -> 409
        assert (
            _http_req(
                port,
                "POST",
                "/api/team_status",
                {"team": "AFAD-AK-01", "status": "Yolda", "pin": DEFAULT_TEAM_PIN},
            )[0]
            == 409
        )
        assert (
            _http_req(
                port,
                "POST",
                "/api/complete_task",
                {"team": "AFAD-AK-01", "pin": DEFAULT_TEAM_PIN},
            )[0]
            == 409
        )

        # Geçersiz durum -> 400
        assert (
            _http_req(
                port,
                "POST",
                "/api/team_status",
                {"team": "UMKE-01", "status": "HACKED", "pin": DEFAULT_TEAM_PIN},
            )[0]
            == 400
        )

        # Konumlu ekip -> 200
        assert (
            _http_req(
                port,
                "POST",
                "/api/team_status",
                {"team": "UMKE-01", "status": "Müdahalede", "pin": DEFAULT_TEAM_PIN},
            )[0]
            == 200
        )

        # Gönüllü enkaz + kapalı yol -> PIN'siz 200
        assert (
            _http_req(
                port,
                "POST",
                "/api/report",
                {"selected_location": "Kongre Caddesi", "lat": 39.905, "lon": 41.271},
            )[0]
            == 200
        )
        assert (
            _http_req(
                port,
                "POST",
                "/api/report_road",
                {"selected_location": "Kongre Caddesi", "lat": 39.905, "lon": 41.271, "note": "Çökme"},
            )[0]
            == 200
        )
        assert len(actions) == 3
    finally:
        srv.stop()


# ----------------------------------------------------------------------
# 4. Masaüstü Uygulama Entegrasyon Testi (Görevlendirme, Destek, JSON Oturum)
# ----------------------------------------------------------------------
def test_app_dispatch_support_and_session_roundtrip(tmp_path: Path) -> None:
    os.environ["AFETNET_HEADLESS_TEST"] = "1"
    from src.app_tk import AfetnetApp, _field_choices_to_features

    app = AfetnetApp()
    app.withdraw()
    try:
        scc = sorted(max(nx.strongly_connected_components(app.graph), key=len))
        app.teams["AFAD-AK-01"] = scc[10]
        app.team_types["AFAD-AK-01"] = "Arama-Kurtarma"
        app.team_statuses["AFAD-AK-01"] = "Müsait"
        app._create_team_of_type("Sağlık (UMKE)")
        app.teams["UMKE-01"] = scc[30]
        app._create_team_of_type("İtfaiye / Ağır Araç")
        app.teams["İTFAİYE-01"] = scc[50]

        app._add_incident_record(
            scc[80],
            {
                "mahalle_adi": "Test Enkaz 1",
                "gerekli_ekipler": ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"],
                **_field_choices_to_features(
                    "Çok Ağır / Yıkım", "Çok (20+)", "Çok Zor / Dar", "Eski / Riskli Bina"
                ),
            },
        )
        app._add_incident_record(
            scc[120],
            {
                "mahalle_adi": "Test Enkaz 2",
                "gerekli_ekipler": ["Arama-Kurtarma", "İtfaiye / Ağır Araç"],
                **_field_choices_to_features("Orta", "Az (1-5)", "Açık", "Yeni Bina"),
            },
        )
        assert len(app.assignments) == 3

        # AFAD-AK-01 Destek Gerekli, UMKE-01 Müsait -> UMKE-01 H1'e destek gider
        app.active_team = "AFAD-AK-01"
        app._on_team_status_changed("Destek Gerekli")
        app.active_team = "UMKE-01"
        app._on_team_status_changed("Müsait")
        assert any(
            s["team"] == "UMKE-01" and s["support_target_team"] == "AFAD-AK-01"
            for s in app.support_assignments
        )

        # İTFAİYE-01 H1 görevini bitirdiğinde 0m ile H1'e kilitlenmemeli, H2'ye yönlenmeli!
        h1_id = int(app.scored_incidents[0]["mahalle_id"])
        h2_id = int(app.scored_incidents[1]["mahalle_id"])
        app._select_incident(h1_id)
        app._complete_role_for_selected_target("İtfaiye / Ağır Araç")
        itf_asgn = next((a for a in app.assignments if a["team"] == "İTFAİYE-01"), None)
        assert itf_asgn is not None and int(itf_asgn["target_id"]) == h2_id
        assert len(app.incidents) == 2

        # Bölge değişiminde _support_priority_teams sızıntısı olmamalı
        app._support_priority_teams.add("AFAD-AK-01")
        app._on_region_selected("Palandöken / Erzurum")
        assert len(app._support_priority_teams) == 0

        # JSON Oturum Kaydet / Yükle (elektrik kesintisi senaryosu)
        app._on_region_selected("Yakutiye / Erzurum")
        session_file = tmp_path / "test_oturum.json"
        app.save_session_to_path(session_file)
        assert session_file.exists()

        app._reset_current_region()
        assert len(app.incidents) == 0

        app.load_session_from_path(session_file)
        assert app.current_region == "yakutiye_erzurum"
        assert len(app.incidents) == 2
        assert app.teams.get("İTFAİYE-01") == scc[80]
    finally:
        app._on_close()
