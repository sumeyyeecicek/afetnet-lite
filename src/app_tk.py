"""AFETNET-Lite: Çevrimdışı Bütünleşik Afet Rota ve Komuta Danışmanı (CustomTkinter + Matplotlib)."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import socket
import threading
import time
from tkinter import filedialog, messagebox, ttk
from typing import Any, Dict, List, Optional, Tuple
import urllib.request
import webbrowser

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.patches import Circle
import networkx as nx
import numpy as np
import pandas as pd
from PIL import Image
import qrcode

from src.config import (
    CACHE_DIR,
    DEFAULT_REGION,
    EARTHQUAKES_CACHE_PATH,
    EXPORTS_DIR,
    SYNTHETIC_DATASET_PATH,
    get_region_config,
)
from src.decision_engine import evaluate_neighborhoods, load_model_bundle
from src.explain import FEATURE_LABELS_TR, analyze_region, explain_neighborhood
from src.lan_server import DEFAULT_TEAM_PIN, LanCommandServer
from src.routing import (
    compute_route,
    load_closed_edges,
    load_graph,
    save_closed_edges,
)

# Koyu Taktiksel Komuta Merkezi Renk Paleti
BG_DARK = "#0F172A"
CARD_BG = "#1E293B"
CARD_ALT = "#162033"
BORDER_COLOR = "#334155"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"
NEON_GREEN = "#22C55E"
NEON_GREEN_DARK = "#15803D"
RED_ALERT = "#EF4444"
RED_BUTTON = "#DC2626"
RED_BUTTON_HOVER = "#B91C1C"
ORANGE_HIGH = "#F97316"
YELLOW_MED = "#EAB308"
AMBER_WARN = "#F59E0B"
AMBER_BG = "#2D2212"
CYAN_ACCENT = "#38BDF8"
ROAD_BASE = "#334155"

REGION_DISPLAY_TO_KEY: Dict[str, str] = {
    "Yakutiye / Erzurum": "yakutiye_erzurum",
    "Palandöken / Erzurum": "palandoken_erzurum",
    "Aziziye / Erzurum": "aziziye_erzurum",
}
REGION_KEY_TO_DISPLAY: Dict[str, str] = {
    v: k for k, v in REGION_DISPLAY_TO_KEY.items()
}

CLASS_COLORS: Dict[str, str] = {
    "Kritik": RED_ALERT,
    "Yüksek": ORANGE_HIGH,
    "Orta": YELLOW_MED,
    "Düşük": NEON_GREEN,
}

CLASS_ACTIONS: Dict[str, str] = {
    "Kritik": "Önerilen Eylem: Derhal 1. öncelikli arama-kurtarma ve sağlık ekibi sevk edin.",
    "Yüksek": "Önerilen Eylem: En yakın uygun ekibi yönlendirin ve alternatif erişimi açık tutun.",
    "Orta": "Önerilen Eylem: Hasar tespit ve destek ekibini ikincil sıraya planlayın.",
    "Düşük": "Önerilen Eylem: Bölgeyi rutin gözlem altında tutun, kaynakları üst önceliklere ayırın.",
}

# Saha personeli dostu seçim -> TOPSIS / Random Forest sayısal eşlemesi (gerçekçi ölçek)
DAMAGE_CHOICES = ["Hafif", "Orta", "Ağır", "Çok Ağır / Yıkım"]
DAMAGE_TO_NUM = {
    "Hafif": 3,
    "Orta": 9,
    "Ağır": 15,
    "Çok Ağır / Yıkım": 21,
}

TRAPPED_CHOICES = ["Az (1-5)", "Orta (5-20)", "Çok (20+)"]
TRAPPED_TO_NUM = {
    "Az (1-5)": (1400, 0.16),
    "Orta (5-20)": (3400, 0.25),
    "Çok (20+)": (5600, 0.34),
}

ACCESS_CHOICES = ["Açık", "Kısmen Zor", "Çok Zor / Dar"]
ACCESS_TO_NUM = {
    "Açık": 8.5,
    "Kısmen Zor": 5.0,
    "Çok Zor / Dar": 2.0,
}

BUILDING_CHOICES = ["Yeni Bina", "Orta Yaşlı", "Eski / Riskli Bina"]
BUILDING_TO_NUM = {
    "Yeni Bina": 10.0,
    "Orta Yaşlı": 28.0,
    "Eski / Riskli Bina": 48.0,
}

DISASTER_SPEED_KMH = 25.0
MAX_ZOOM_FACTOR = 3.0
KANDILLI_API_URL = "https://api.orhanaydogdu.com.tr/deprem/kandilli/live?limit=15"

TEAM_COLORS: List[str] = [
    "#0284C7",  # Parlak Mavi
    "#7C3AED",  # Mor
    "#0D9488",  # Turkuaz
    "#2563EB",  # Kraliyet Mavisi
    "#DB2777",  # Eflatun
    "#0891B2",  # Camgöbeği
]

TEAM_TYPE_CONFIG: Dict[str, Dict[str, str]] = {
    "Arama-Kurtarma": {"prefix": "AFAD-AK", "color": "#0284C7", "short": "AK"},
    "Sağlık (UMKE)": {"prefix": "UMKE", "color": "#0D9488", "short": "UMKE"},
    "İtfaiye / Ağır Araç": {"prefix": "İTFAİYE", "color": "#7C3AED", "short": "İTF"},
}
DEFAULT_TEAM_CODE = "AFAD-AK-01"
DEFAULT_TEAM_TYPE = "Arama-Kurtarma"

TEAM_STATUS_CHOICES: List[str] = [
    "Müsait",
    "Yolda",
    "Müdahalede",
    "Destek Gerekli",
]

# Her 3 pilot bölge için güvenli toplanma alanları (harita sınırları içinde göreli konumlar)
SAFE_ASSEMBLY_TEMPLATES: Dict[str, List[Tuple[str, float, float]]] = {
    "yakutiye_erzurum": [
        ("Toplanma Alanı 1 (Kent Meydanı)", 0.52, 0.42),
        ("Toplanma Alanı 2 (Şükrüpaşa Parkı)", 0.48, 0.80),
        ("Toplanma Alanı 3 (Kombina Sahası)", 0.24, 0.54),
        ("Toplanma Alanı 4 (Karskapı Parkı)", 0.78, 0.34),
    ],
    "palandoken_erzurum": [
        ("Toplanma Alanı 1 (Yenişehir Parkı)", 0.50, 0.50),
        ("Toplanma Alanı 2 (Yıldızkent Meydanı)", 0.28, 0.34),
        ("Toplanma Alanı 3 (Solakzade Sahası)", 0.72, 0.66),
        ("Toplanma Alanı 4 (Kayakyolu Parkı)", 0.42, 0.78),
    ],
    "aziziye_erzurum": [
        ("Toplanma Alanı 1 (Dadaşkent Meydanı)", 0.52, 0.48),
        ("Toplanma Alanı 2 (Saltuklu Parkı)", 0.30, 0.62),
        ("Toplanma Alanı 3 (Selçuklu Sahası)", 0.72, 0.56),
        ("Toplanma Alanı 4 (Gezköy Alanı)", 0.46, 0.26),
    ],
}


def check_internet_connectivity(timeout: float = 3.0) -> bool:
    """Arayüzü dondurmadan arka planda internet erişimini kontrol eder."""
    for host, port in (("api.orhanaydogdu.com.tr", 443), ("1.1.1.1", 443)):
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def fetch_live_earthquakes(
    limit: int = 15,
    timeout: float = 4.0,
    cache_path: Path = EARTHQUAKES_CACHE_PATH,
) -> Dict[str, Any]:
    """
    Kandilli canlı deprem API'sinden son depremleri çeker ve önbelleğe kaydeder.
    İnternet yoksa veya API erişilemezse hata vermeden önbellekteki kayıtları döndürür.
    """
    url = f"https://api.orhanaydogdu.com.tr/deprem/kandilli/live?limit={limit}"
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "AFETNET-Lite/1.0 (Offline-First Disaster Support)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))

        raw_list = payload.get("result", []) if isinstance(payload, dict) else []
        items: List[Dict[str, Any]] = []
        for entry in raw_list[:limit]:
            items.append(
                {
                    "date": str(entry.get("date_time") or entry.get("date") or "—"),
                    "title": str(entry.get("title") or "Bilinmeyen Konum"),
                    "mag": float(entry.get("mag") or 0.0),
                    "depth": float(entry.get("depth") or 0.0),
                }
            )

        fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with cache_path.open("w", encoding="utf-8") as f:
            json.dump(
                {"fetched_at": fetched_at, "source": "Kandilli", "items": items},
                f,
                ensure_ascii=False,
                indent=2,
            )

        return {
            "online": True,
            "items": items,
            "fetched_at": fetched_at,
            "message": f"Canlı Kandilli verisi güncel ({fetched_at})",
        }
    except Exception:
        cached_items: List[Dict[str, Any]] = []
        fetched_at = ""
        if cache_path.exists():
            try:
                with cache_path.open("r", encoding="utf-8") as f:
                    cached = json.load(f)
                cached_items = list(cached.get("items", []))
                fetched_at = str(cached.get("fetched_at", ""))
            except Exception:
                cached_items = []

        return {
            "online": False,
            "items": cached_items,
            "fetched_at": fetched_at,
            "message": "İnternet bağlantısı yok — çevrimdışı saha modu aktif",
        }


class EarthquakesWindow(ctk.CTkToplevel):
    """Kandilli canlı deprem listesini (ve çevrimdışı önbelleği) gösteren koyu tema pencere."""

    def __init__(self, parent: "AfetnetApp") -> None:
        super().__init__(parent)
        self.parent_app = parent
        self.title("AFETNET-Lite — Canlı Rasathane (Son 15 Deprem)")
        self.geometry("780x500")
        self.minsize(680, 400)
        self.configure(fg_color=BG_DARK)
        self.transient(parent)

        header = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        header.pack(fill="x", padx=14, pady=(12, 8))

        ctk.CTkLabel(
            header,
            text="🌍 Canlı Rasathane — Son 15 Deprem (Kandilli)",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left", padx=14, pady=10)

        self.refresh_btn = ctk.CTkButton(
            header,
            text="↻ Yenile",
            command=self.refresh_async,
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            width=90,
            height=30,
            corner_radius=6,
        )
        self.refresh_btn.pack(side="right", padx=14, pady=8)

        self.status_banner = ctk.CTkFrame(
            self,
            fg_color=CARD_ALT,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        self.status_banner.pack(fill="x", padx=14, pady=(0, 8))

        self.status_lbl = ctk.CTkLabel(
            self.status_banner,
            text="Kandilli Rasathanesi verileri arka planda alınıyor...",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=CYAN_ACCENT,
            anchor="w",
        )
        self.status_lbl.pack(fill="x", padx=12, pady=7)

        table_wrap = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        table_wrap.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        cols = ("date", "title", "mag", "depth")
        self.tree = ttk.Treeview(
            table_wrap,
            columns=cols,
            show="headings",
            style="Dark.Treeview",
            selectmode="browse",
        )
        self.tree.heading("date", text="Tarih / Saat")
        self.tree.heading("title", text="Bölge / Yer")
        self.tree.heading("mag", text="Büyüklük (M)")
        self.tree.heading("depth", text="Derinlik (km)")

        self.tree.column("date", width=150, anchor="center")
        self.tree.column("title", width=360, anchor="w")
        self.tree.column("mag", width=105, anchor="center")
        self.tree.column("depth", width=105, anchor="center")

        self.tree.tag_configure("normal", background=BG_DARK, foreground=TEXT_PRIMARY)
        self.tree.tag_configure("high", background="#3B2412", foreground="#FDBA74")
        self.tree.tag_configure("severe", background="#3B1515", foreground="#FCA5A5")

        yscroll = ttk.Scrollbar(table_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        yscroll.pack(side="right", fill="y", padx=(0, 10), pady=10)

        self.refresh_async()

    def refresh_async(self) -> None:
        self.refresh_btn.configure(state="disabled")
        self.status_lbl.configure(
            text="Kandilli Rasathanesi verileri alınıyor...", text_color=CYAN_ACCENT
        )

        def _worker() -> None:
            result = fetch_live_earthquakes(limit=15, timeout=4.0)
            if self.winfo_exists():
                self.after(0, lambda: self._populate(result))

        threading.Thread(target=_worker, daemon=True).start()

    def _populate(self, result: Dict[str, Any]) -> None:
        if not self.winfo_exists():
            return
        self.refresh_btn.configure(state="normal")
        for item in self.tree.get_children():
            self.tree.delete(item)

        is_online = bool(result.get("online"))
        items = result.get("items", [])
        fetched_at = result.get("fetched_at", "")

        # Üst bardaki bağlantı rozetini de güncel tut
        self.parent_app._apply_connectivity_badge(is_online)

        if is_online:
            self.status_banner.configure(fg_color="#064E3B", border_color=NEON_GREEN)
            self.status_lbl.configure(
                text=f"● ÇEVRİMİÇİ — {result['message']} ({len(items)} kayıt önbelleklendi)",
                text_color="#6EE7B7",
            )
        else:
            self.status_banner.configure(fg_color=AMBER_BG, border_color=AMBER_WARN)
            cache_note = (
                f" | Önbellekteki son kayıtlar gösteriliyor ({fetched_at})"
                if items
                else " | Önbellekte kayıt bulunmuyor"
            )
            self.status_lbl.configure(
                text=f"⚠ {result['message']}{cache_note}",
                text_color=AMBER_WARN,
            )

        for eq in items:
            mag = float(eq["mag"])
            tag = "severe" if mag >= 5.0 else ("high" if mag >= 4.0 else "normal")
            self.tree.insert(
                "",
                "end",
                values=(
                    eq["date"],
                    eq["title"],
                    f"M {mag:.1f}",
                    f"{float(eq['depth']):.1f} km",
                ),
                tags=(tag,),
            )


def _truncate(text: str, max_len: int = 24) -> str:
    return text if len(text) <= max_len else text[: max_len - 1].rstrip() + "…"


def _format_eta(length_m: float) -> str:
    minutes = (length_m / 1000.0) / DISASTER_SPEED_KMH * 60.0
    if minutes < 1.0:
        return "<1 dk"
    return f"~{int(round(minutes))} dk"


def _field_choices_to_features(
    damage_lbl: str, trapped_lbl: str, access_lbl: str, building_lbl: str
) -> Dict[str, Any]:
    nufus, yasli = TRAPPED_TO_NUM[trapped_lbl]
    return {
        "nufus": nufus,
        "hasar_ihbari": DAMAGE_TO_NUM[damage_lbl],
        "erisilebilirlik": ACCESS_TO_NUM[access_lbl],
        "yasli_cocuk_orani": yasli,
        "ort_bina_yasi": BUILDING_TO_NUM[building_lbl],
        "hasar_durumu_lbl": damage_lbl,
        "mahsur_kisi_lbl": trapped_lbl,
        "ulasim_durumu_lbl": access_lbl,
        "bina_durumu_lbl": building_lbl,
    }


class LanInfoDialog(ctk.CTkToplevel):
    """Yerel Ağ (LAN) portal adresini, yetkili PIN bilgisini ve QR kodunu sade şekilde gösteren pencere."""

    def __init__(self, parent: ctk.CTk, ip: str, port: int, team_pin: str = DEFAULT_TEAM_PIN) -> None:
        super().__init__(parent)
        self.title("Yerel Ağ (LAN) Bağlantısı")
        self.geometry("680x355")
        self.resizable(False, False)
        self.configure(fg_color=BG_DARK)
        self.transient(parent)
        self.grab_set()

        ctk.CTkLabel(
            self,
            text="📡 Yerel Ağ (LAN) Aktif — İnternetsiz Bağlantı",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=NEON_GREEN,
        ).pack(anchor="w", padx=18, pady=(14, 6))

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(2, 8))
        body.grid_columnconfigure(0, weight=7)
        body.grid_columnconfigure(1, weight=3)
        body.grid_rowconfigure(0, weight=1)

        # Sol taraf: Tek Portal Adresi + Yetkili PIN + kısa açıklama
        left_col = ctk.CTkFrame(body, fg_color="transparent")
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        portal_lan_url = f"http://{ip}:{port}/"
        portal_local_url = f"http://127.0.0.1:{port}/"

        row = ctk.CTkFrame(
            left_col,
            fg_color=CARD_BG,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        row.pack(fill="x", pady=(4, 8))

        ctk.CTkLabel(
            row,
            text="Bağlantı Adresi",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_MUTED,
            anchor="w",
        ).pack(anchor="w", padx=12, pady=(8, 4))

        url_bar = ctk.CTkFrame(row, fg_color="transparent")
        url_bar.pack(fill="x", padx=10, pady=(0, 10))

        entry = ctk.CTkEntry(
            url_bar,
            fg_color=BG_DARK,
            border_color=BORDER_COLOR,
            text_color=CYAN_ACCENT,
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            height=32,
        )
        entry.insert(0, portal_lan_url)
        entry.configure(state="readonly")
        entry.pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(
            url_bar,
            text="Kopyala",
            command=lambda u=portal_lan_url: self._copy(u),
            fg_color="#334155",
            hover_color="#475569",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            width=66,
            height=32,
            corner_radius=6,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            url_bar,
            text="Tarayıcıda Aç",
            command=lambda u=portal_local_url: webbrowser.open(u),
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            width=96,
            height=32,
            corner_radius=6,
        ).pack(side="right")

        pin_banner = ctk.CTkFrame(
            left_col,
            fg_color=AMBER_BG,
            corner_radius=8,
            border_width=1,
            border_color=AMBER_WARN,
        )
        pin_banner.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(
            pin_banner,
            text=f"🔐 Yetkili Ekip PIN: {team_pin}   (Saha Ekibi için — Gönüllü herkese açıktır)",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color="#FCD34D",
            anchor="w",
        ).pack(anchor="w", padx=12, pady=8)

        note_box = ctk.CTkFrame(
            left_col,
            fg_color=CARD_ALT,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        note_box.pack(fill="x", pady=(0, 4))

        ctk.CTkLabel(
            note_box,
            text=(
                "Aynı Wi-Fi veya Hotspot'a bağlı telefon/tabletlerden QR kodu okutarak ya da "
                "yukarıdaki adresten bağlanın.\nAçılan tek portal ekranından Saha Ekibi (PIN ile) "
                "veya Gönüllü rolü seçilebilir."
            ),
            justify="left",
            wraplength=410,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="#CBD5E1",
        ).pack(anchor="w", padx=12, pady=9)

        self.copy_lbl = ctk.CTkLabel(
            left_col,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color="#6EE7B7",
        )
        self.copy_lbl.pack(anchor="w", pady=(2, 0))

        # Sağ taraf: Portal (LAN) QR Kodu
        qr_card = ctk.CTkFrame(
            body,
            fg_color=CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        qr_card.grid(row=0, column=1, sticky="nsew")

        ctk.CTkLabel(
            qr_card,
            text="Hızlı Mobil Bağlantı",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(pady=(12, 8))

        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=6,
            border=2,
        )
        qr.add_data(portal_lan_url)
        qr.make(fit=True)
        pil_qr = qr.make_image(fill_color="#0F172A", back_color="#FFFFFF").convert("RGB")
        self._qr_ctk_img = ctk.CTkImage(
            light_image=pil_qr, dark_image=pil_qr, size=(158, 158)
        )
        ctk.CTkLabel(qr_card, text="", image=self._qr_ctk_img).pack(pady=(2, 8))

        ctk.CTkLabel(
            qr_card,
            text="Telefon kamerasıyla\nokutarak bağlanın",
            justify="center",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=CYAN_ACCENT,
        ).pack(pady=(0, 10))

        ctk.CTkButton(
            self,
            text="Kapat",
            command=self.destroy,
            fg_color="#334155",
            hover_color="#475569",
            width=110,
            height=32,
        ).pack(pady=(0, 12))

        self.bind("<Escape>", lambda _e: self.destroy())

    def _copy(self, url: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(url)
        self.update()
        self.copy_lbl.configure(text=f"✓ Panoya kopyalandı: {url}")


class AddTeamDialog(ctk.CTkToplevel):
    """Tek tıkla uzmanlık tipine göre yeni ekip ekleme penceresi."""

    def __init__(self, parent: ctk.CTk) -> None:
        super().__init__(parent)
        self.title("Yeni Ekip Ekle")
        self.geometry("360x245")
        self.resizable(False, False)
        self.configure(fg_color=BG_DARK)
        self.transient(parent)
        self.grab_set()

        self.result: Optional[str] = None

        ctk.CTkLabel(
            self,
            text="+ Yeni Saha Ekibi Oluştur",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=CYAN_ACCENT,
        ).pack(anchor="w", padx=18, pady=(14, 4))

        ctk.CTkLabel(
            self,
            text="Ekip uzmanlık tipini seçin:",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=18, pady=(0, 12))

        buttons = [
            ("Arama-Kurtarma", "🪖 Arama-Kurtarma (AFAD-AK)", "#0284C7", "#0369A1"),
            ("Sağlık (UMKE)", "🚑 Sağlık / Ambulans (UMKE)", "#0D9488", "#0F766E"),
            ("İtfaiye / Ağır Araç", "🚒 İtfaiye / Ağır Araç (İTFAİYE)", "#7C3AED", "#6D28D9"),
        ]
        for ttype, label, fg, hov in buttons:
            ctk.CTkButton(
                self,
                text=label,
                command=lambda t=ttype: self._pick(t),
                fg_color=fg,
                hover_color=hov,
                text_color="#FFFFFF",
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                height=38,
                corner_radius=8,
            ).pack(fill="x", padx=18, pady=(0, 8))

        self.bind("<Escape>", lambda _e: self.destroy())

    def _pick(self, team_type: str) -> None:
        self.result = team_type
        self.destroy()


class SimulationDialog(ctk.CTkToplevel):
    """Deprem Merkez Üssü & Tatbikat Başlat penceresi (çoklu merkez üssü + opsiyonel yol kapatma)."""

    def __init__(self, parent: ctk.CTk, epicenter_count: int = 0) -> None:
        super().__init__(parent)
        self.title("Deprem Merkez Üssü & Tatbikat Başlat")
        self.geometry("430x325")
        self.resizable(False, False)
        self.configure(fg_color=BG_DARK)
        self.transient(parent)
        self.grab_set()

        self.result: Optional[Tuple[str, float, bool]] = None

        ctk.CTkLabel(
            self,
            text="⚡ Deprem Merkez Üssü & Tatbikat",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=RED_ALERT,
        ).pack(anchor="w", padx=18, pady=(14, 4))

        ctk.CTkLabel(
            self,
            text=(
                f"Mevcut merkez üssü sayısı: {epicenter_count}. Yeni merkez üssü eklendiğinde "
                f"otomatik ekip veya ihbar oluşturulmaz; kontrol sizde kalır."
            ),
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
            wraplength=390,
            justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 10))

        mw_card = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        mw_card.pack(fill="x", padx=18, pady=(0, 10))

        ctk.CTkLabel(
            mw_card,
            text="Deprem Büyüklüğü (Mw):",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left", padx=12, pady=9)

        self.mw_entry = ctk.CTkEntry(
            mw_card,
            width=90,
            height=30,
            fg_color=BG_DARK,
            border_color=BORDER_COLOR,
            text_color=AMBER_WARN,
            font=ctk.CTkFont(family="Consolas", size=13, weight="bold"),
        )
        self.mw_entry.insert(0, "6.5")
        self.mw_entry.pack(side="right", padx=12, pady=9)

        self.auto_close_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            self,
            text="Yakın yolları otomatik kapat (enkaz simülasyonu)",
            variable=self.auto_close_var,
            fg_color=RED_BUTTON,
            hover_color=RED_BUTTON_HOVER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        ).pack(anchor="w", padx=20, pady=(0, 12))

        ctk.CTkButton(
            self,
            text="Haritadan Merkez Üssü Seç",
            command=lambda: self._choose("pick"),
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            height=34,
            corner_radius=8,
        ).pack(fill="x", padx=18, pady=(0, 7))

        ctk.CTkButton(
            self,
            text="Bölge Merkezinde Ekle",
            command=lambda: self._choose("center"),
            fg_color=RED_BUTTON,
            hover_color=RED_BUTTON_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            height=34,
            corner_radius=8,
        ).pack(fill="x", padx=18, pady=(0, 7))

        ctk.CTkButton(
            self,
            text="Merkez Üslerini Temizle",
            command=lambda: self._choose("clear"),
            fg_color="#334155",
            hover_color="#475569",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=30,
            corner_radius=8,
        ).pack(fill="x", padx=18, pady=(0, 10))

        self.bind("<Escape>", lambda _e: self.destroy())

    def _choose(self, mode: str) -> None:
        try:
            mw = float(self.mw_entry.get().replace(",", ".").strip())
            mw = float(np.clip(mw, 3.5, 9.0))
        except ValueError:
            mw = 6.5
        self.result = (mode, round(mw, 1), bool(self.auto_close_var.get()))
        self.destroy()


class IncidentDialog(ctk.CTkToplevel):
    """Saha personeline uygun sade Yeni / Düzenle Enkaz İhbarı penceresi."""

    def __init__(
        self,
        parent: ctk.CTk,
        default_name: str,
        initial_data: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(parent)
        is_edit = initial_data is not None
        self.title("Enkaz İhbarını Düzenle" if is_edit else "Yeni Enkaz İhbarı Ekle")
        self.geometry("450x510")
        self.resizable(False, False)
        self.configure(fg_color=BG_DARK)
        self.transient(parent)
        self.grab_set()

        self.result: Optional[Dict[str, Any]] = None

        ctk.CTkLabel(
            self,
            text="Enkaz İhbarını Düzenle" if is_edit else "Yeni Enkaz / Hasar İhbarı",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color=ORANGE_HIGH,
        ).pack(anchor="w", padx=18, pady=(14, 4))

        ctk.CTkLabel(
            self,
            text="Saha gözlemini seçin; TOPSIS ve Yapay Zeka (ML) önceliği otomatik hesaplar.",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
            wraplength=390,
            justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 10))

        form = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        form.pack(fill="both", expand=True, padx=16, pady=(0, 12))

        # 1) Konum / İhbar Adı
        row1 = ctk.CTkFrame(form, fg_color="transparent")
        row1.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkLabel(
            row1,
            text="Konum / İhbar Adı",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
            width=155,
            anchor="w",
        ).pack(side="left")
        self.name_entry = ctk.CTkEntry(
            row1,
            fg_color=BG_DARK,
            border_color=BORDER_COLOR,
            text_color=TEXT_PRIMARY,
            height=32,
        )
        self.name_entry.insert(
            0, initial_data["mahalle_adi"] if is_edit else default_name
        )
        self.name_entry.pack(side="right", fill="x", expand=True)

        # 2-5) Pratik Saha Seçicileri
        self.damage_var = ctk.StringVar(
            value=initial_data.get("hasar_durumu_lbl", "Ağır") if is_edit else "Ağır"
        )
        self.trapped_var = ctk.StringVar(
            value=initial_data.get("mahsur_kisi_lbl", "Orta (5-20)")
            if is_edit
            else "Orta (5-20)"
        )
        self.access_var = ctk.StringVar(
            value=initial_data.get("ulasim_durumu_lbl", "Kısmen Zor")
            if is_edit
            else "Kısmen Zor"
        )
        self.building_var = ctk.StringVar(
            value=initial_data.get("bina_durumu_lbl", "Eski / Riskli Bina")
            if is_edit
            else "Eski / Riskli Bina"
        )

        dropdowns = [
            ("Enkaz / Hasar Durumu", self.damage_var, DAMAGE_CHOICES),
            ("Tahmini Mahsur Kişi", self.trapped_var, TRAPPED_CHOICES),
            ("Ulaşım Durumu", self.access_var, ACCESS_CHOICES),
            ("Bina Durumu", self.building_var, BUILDING_CHOICES),
        ]
        for label_txt, var, values in dropdowns:
            row = ctk.CTkFrame(form, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=6)
            ctk.CTkLabel(
                row,
                text=label_txt,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                text_color=TEXT_PRIMARY,
                width=155,
                anchor="w",
            ).pack(side="left")
            ctk.CTkOptionMenu(
                row,
                variable=var,
                values=values,
                fg_color=BG_DARK,
                button_color="#2563EB",
                button_hover_color="#1D4ED8",
                dropdown_fg_color=CARD_BG,
                dropdown_hover_color="#334155",
                text_color=TEXT_PRIMARY,
                height=32,
            ).pack(side="right", fill="x", expand=True)

        # 6) Bu Hedefe Yönlendirilecek Ekipler (3 uzmanlık da varsayılan olarak işaretli)
        all_types = ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"]
        init_req = (
            list(initial_data.get("gerekli_ekipler", all_types))
            if is_edit
            else list(all_types)
        )
        self.req_ak_var = ctk.BooleanVar(value="Arama-Kurtarma" in init_req)
        self.req_umke_var = ctk.BooleanVar(value="Sağlık (UMKE)" in init_req)
        self.req_itf_var = ctk.BooleanVar(value="İtfaiye / Ağır Araç" in init_req)

        req_frame = ctk.CTkFrame(
            form,
            fg_color=BG_DARK,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        req_frame.pack(fill="x", padx=12, pady=(8, 8))

        ctk.CTkLabel(
            req_frame,
            text="Bu Hedefe Yönlendirilecek Ekipler:",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=CYAN_ACCENT,
            anchor="w",
        ).pack(anchor="w", padx=10, pady=(6, 4))

        for txt, var, col in (
            ("AFAD-AK (Arama-Kurtarma)", self.req_ak_var, "#0284C7"),
            ("UMKE (Sağlık)", self.req_umke_var, "#0D9488"),
            ("İTFAİYE (Ağır Araç / Yangın)", self.req_itf_var, "#7C3AED"),
        ):
            ctk.CTkCheckBox(
                req_frame,
                text=txt,
                variable=var,
                fg_color=col,
                hover_color=col,
                text_color=TEXT_PRIMARY,
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            ).pack(anchor="w", padx=12, pady=3)

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 14))

        ctk.CTkButton(
            btn_row,
            text="İptal",
            command=self.destroy,
            fg_color="#334155",
            hover_color="#475569",
            width=110,
            height=36,
        ).pack(side="left")

        ctk.CTkButton(
            btn_row,
            text="Kaydet ve Sırala" if is_edit else "+ İhbarı Ekle ve Sırala",
            command=self._submit,
            fg_color=ORANGE_HIGH,
            hover_color="#EA580C",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            height=36,
        ).pack(side="right", fill="x", expand=True, padx=(10, 0))

        self.bind("<Return>", lambda _e: self._submit())
        self.bind("<Escape>", lambda _e: self.destroy())

    def _submit(self) -> None:
        name = self.name_entry.get().strip() or "Enkaz İhbarı"
        features = _field_choices_to_features(
            self.damage_var.get(),
            self.trapped_var.get(),
            self.access_var.get(),
            self.building_var.get(),
        )
        req_teams: List[str] = []
        if self.req_ak_var.get():
            req_teams.append("Arama-Kurtarma")
        if self.req_umke_var.get():
            req_teams.append("Sağlık (UMKE)")
        if self.req_itf_var.get():
            req_teams.append("İtfaiye / Ağır Araç")
        if not req_teams:
            req_teams = ["Arama-Kurtarma"]

        self.result = {"mahalle_adi": name, "gerekli_ekipler": req_teams, **features}
        self.destroy()


class AfetnetApp(ctk.CTk):
    """AFETNET-Lite bütünleşik masaüstü komuta merkezi uygulaması."""

    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.title("AFETNET-Lite — Çevrimdışı Afet Rota & Komuta Danışmanı")
        self.geometry("1440x860")
        self.minsize(1160, 700)
        self.configure(fg_color=BG_DARK)

        # Uygulama durumu
        self.current_region: str = DEFAULT_REGION
        self.graph: Optional[nx.MultiDiGraph] = None
        self.node_ids: np.ndarray = np.array([], dtype=np.int64)
        self.node_xy: np.ndarray = np.empty((0, 2), dtype=float)
        self.edge_list: List[Tuple[int, int, int]] = []
        self.edge_segments: np.ndarray = np.empty((0, 2, 2), dtype=float)
        self.edge_midpoints: np.ndarray = np.empty((0, 2), dtype=float)

        # Çevrimdışı harita altlığı ve etiket önbelleği
        self._basemap_cache: Dict[str, Tuple[Optional[np.ndarray], Optional[List[float]]]] = {}
        self._labels_cache: Dict[str, List[Dict[str, Any]]] = {}
        self.basemap_img: Optional[np.ndarray] = None
        self.basemap_extent: Optional[List[float]] = None
        self.map_labels: List[Dict[str, Any]] = []

        # Harita zoom & pan durumu
        self.full_xlim: Optional[Tuple[float, float]] = None
        self.full_ylim: Optional[Tuple[float, float]] = None
        self.view_xlim: Optional[Tuple[float, float]] = None
        self.view_ylim: Optional[Tuple[float, float]] = None
        self._press_xy_px: Optional[Tuple[float, float]] = None
        self._pan_start_xlim: Optional[Tuple[float, float]] = None
        self._pan_start_ylim: Optional[Tuple[float, float]] = None
        self._is_panning: bool = False

        # Bütünleşik çoklu ekip + dinamik ihbar + oturum hafızası
        self.region_states: Dict[str, Dict[str, Any]] = {}
        self.teams: Dict[str, Optional[int]] = {DEFAULT_TEAM_CODE: None}
        self.team_types: Dict[str, str] = {DEFAULT_TEAM_CODE: DEFAULT_TEAM_TYPE}
        self.team_statuses: Dict[str, str] = {DEFAULT_TEAM_CODE: "Müsait"}
        self.active_team: str = DEFAULT_TEAM_CODE
        self.assignments: List[Dict[str, Any]] = []
        self.support_assignments: List[Dict[str, Any]] = []
        self.primary_assignment: Optional[Dict[str, Any]] = None
        self._support_priority_teams: set = set()
        self._manual_released_targets: Dict[str, int] = {}
        self.unreachable_teams: set = set()
        self.has_unreachable_route: bool = False

        # Yetki modu, güvenli toplanma alanları ve çoklu deprem merkez üsleri
        self.role_mode: str = "Komuta"
        self.show_safe_zones: bool = True
        self.safe_zones: List[Dict[str, Any]] = []
        self.epicenters: List[Dict[str, Any]] = []
        self._picking_epicenter: bool = False
        self._pending_epicenter_mw: float = 6.5
        self._pending_auto_close: bool = False

        # İnternetsiz Yerel Ağ (LAN) sunucusu durumu
        self.lan_server: Optional[LanCommandServer] = None
        self._lan_snapshot: Dict[str, Any] = {}
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.closed_edges: List[Tuple[int, int, Optional[int]]] = []
        self.incidents: List[Dict[str, Any]] = []
        self.completed_incidents: List[Dict[str, Any]] = []
        self.selected_incident_id: Optional[int] = None
        self._next_incident_id: int = 1001
        self.scored_incidents: List[Dict[str, Any]] = []
        self.incident_explanations: List[Dict[str, Any]] = []

        self.old_primary_route: Optional[Dict[str, Any]] = None
        self.primary_route: Optional[Dict[str, Any]] = None
        self.continuation_routes: List[Dict[str, Any]] = []
        self.last_route_ms: Optional[float] = None
        self.algorithm: str = "astar"
        self.prefer_main_roads: bool = True
        self.interaction_mode: str = "Ekip Seç"
        self._demo_after_id: Optional[str] = None
        self._headless_smoke: bool = False

        # Karar destek durumu
        self.model_bundle: Dict[str, Any] = load_model_bundle()
        self.full_dataset_df: pd.DataFrame = pd.read_csv(SYNTHETIC_DATASET_PATH)
        self.region_eval_df: Optional[pd.DataFrame] = None
        self.region_explanations: List[Dict[str, Any]] = []
        self.advisor_view_mode: str = "Aktif Enkaz İhbarları"
        self._advisor_lookup: Dict[int, Tuple[Dict[str, Any], pd.Series]] = {}

        # Arayüzü oluştur
        self._build_top_bar()
        self._build_kpi_bar()
        self._build_tabs()

        # Varsayılan bölgeyi temiz şekilde yükle ve bağlantıyı arka planda kontrol et
        self._load_region(self.current_region, initial=True)
        self._check_connectivity_async()

    # ------------------------------------------------------------------
    # Üst Kontrol Barı & KPI Kartları
    # ------------------------------------------------------------------
    def _build_top_bar(self) -> None:
        bar = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_COLOR,
            height=62,
        )
        bar.pack(fill="x", padx=12, pady=(10, 6))
        bar.pack_propagate(False)

        # Sol: Başlık + Çevrimdışı rozeti + Ekip Kodu
        left = ctk.CTkFrame(bar, fg_color="transparent")
        left.pack(side="left", padx=12, pady=10)

        ctk.CTkLabel(
            left,
            text="AFETNET-Lite",
            font=ctk.CTkFont(family="Segoe UI", size=19, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left", padx=(0, 10))

        self.conn_badge = ctk.CTkFrame(
            left,
            fg_color="#1E293B",
            corner_radius=12,
            border_width=1,
            border_color=AMBER_WARN,
            cursor="hand2",
        )
        self.conn_badge.pack(side="left", padx=(0, 10))
        self.conn_badge_lbl = ctk.CTkLabel(
            self.conn_badge,
            text="● ÇEVRİMDIŞI MOD",
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            text_color="#FCD34D",
            cursor="hand2",
        )
        self.conn_badge_lbl.pack(padx=8, pady=2)
        for w in (self.conn_badge, self.conn_badge_lbl):
            w.bind("<Button-1>", lambda _e: self._check_connectivity_async(manual=True))

        ctk.CTkLabel(
            left,
            text="Ekip:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(side="left", padx=(0, 5))

        self.team_var = ctk.StringVar(value=self.active_team)
        self.team_menu = ctk.CTkOptionMenu(
            left,
            values=list(self.teams.keys()),
            variable=self.team_var,
            command=self._on_team_selected,
            width=130,
            height=30,
            fg_color=BG_DARK,
            button_color="#0284C7",
            button_hover_color="#0369A1",
            dropdown_fg_color=CARD_BG,
            dropdown_hover_color="#334155",
            text_color=CYAN_ACCENT,
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
        )
        self.team_menu.pack(side="left", padx=(0, 5))

        self.add_team_btn = ctk.CTkButton(
            left,
            text="+ Ekip",
            command=self._add_new_team,
            fg_color="#0369A1",
            hover_color="#0284C7",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=30,
            width=58,
            corner_radius=6,
        )
        self.add_team_btn.pack(side="left")

        # Orta: Bölge Paketi Seçici
        center = ctk.CTkFrame(bar, fg_color="transparent")
        center.pack(side="left", expand=True)

        ctk.CTkLabel(
            center,
            text="Bölge:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(side="left", padx=(0, 6))

        self.region_var = ctk.StringVar(value=REGION_KEY_TO_DISPLAY[self.current_region])
        self.region_menu = ctk.CTkOptionMenu(
            center,
            values=list(REGION_DISPLAY_TO_KEY.keys()),
            variable=self.region_var,
            command=self._on_region_selected,
            width=195,
            height=32,
            fg_color=BG_DARK,
            button_color="#2563EB",
            button_hover_color="#1D4ED8",
            dropdown_fg_color=CARD_BG,
            dropdown_hover_color="#334155",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.region_menu.pack(side="left")

        # Sağ: Son Depremler + Rapor Kaydet + DEPREM BAŞLAT + Sıfırla
        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.pack(side="right", padx=12, pady=10)

        self.quakes_btn = ctk.CTkButton(
            right,
            text="🌍 Son Depremler",
            command=self._open_earthquakes_window,
            fg_color="#1D4ED8",
            hover_color="#1E40AF",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=34,
            width=126,
            corner_radius=8,
        )
        self.quakes_btn.pack(side="left", padx=(0, 5))

        self.report_btn = ctk.CTkButton(
            right,
            text="📄 Rapor Kaydet",
            command=self._export_status_report,
            fg_color="#0F766E",
            hover_color="#115E59",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=34,
            width=114,
            corner_radius=8,
        )
        self.report_btn.pack(side="left", padx=(0, 5))

        self.demo_btn = ctk.CTkButton(
            right,
            text="⚡ Tatbikat / Simülasyon",
            command=self._start_earthquake_demo,
            fg_color=RED_BUTTON,
            hover_color=RED_BUTTON_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=34,
            width=158,
            corner_radius=8,
        )
        self.demo_btn.pack(side="left", padx=(0, 5))

        self.reset_btn = ctk.CTkButton(
            right,
            text="Sıfırla",
            command=self._reset_current_region,
            fg_color="#334155",
            hover_color="#475569",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=34,
            width=66,
            corner_radius=8,
        )
        self.reset_btn.pack(side="left")

        # İkinci ince komuta şeridi: Ekip Durumu + Yetki (Komuta | Gönüllü İzleme)
        sub_bar = ctk.CTkFrame(
            self,
            fg_color=CARD_ALT,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
            height=40,
        )
        sub_bar.pack(fill="x", padx=12, pady=(0, 6))
        sub_bar.pack_propagate(False)

        sub_left = ctk.CTkFrame(sub_bar, fg_color="transparent")
        sub_left.pack(side="left", padx=12, pady=5)

        ctk.CTkLabel(
            sub_left,
            text="Seçili Ekip Durumu:",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(side="left", padx=(0, 6))

        self.team_status_var = ctk.StringVar(value="Müsait")
        self.team_status_menu = ctk.CTkOptionMenu(
            sub_left,
            values=TEAM_STATUS_CHOICES,
            variable=self.team_status_var,
            command=self._on_team_status_changed,
            width=142,
            height=26,
            fg_color=BG_DARK,
            button_color="#334155",
            button_hover_color="#475569",
            dropdown_fg_color=CARD_BG,
            dropdown_hover_color="#334155",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.team_status_menu.pack(side="left", padx=(0, 12))

        self.lan_btn = ctk.CTkButton(
            sub_left,
            text="📡 Yerel Ağ (LAN): Kapalı",
            command=self._toggle_lan_server,
            fg_color="#334155",
            hover_color="#475569",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=26,
            width=168,
            corner_radius=6,
        )
        self.lan_btn.pack(side="left", padx=(0, 6))

        self.lan_open_btn = ctk.CTkButton(
            sub_left,
            text="🌐 Adresler / Aç",
            command=self._show_lan_dialog,
            fg_color="#1D4ED8",
            hover_color="#1E40AF",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=26,
            width=116,
            corner_radius=6,
            state="disabled",
        )
        self.lan_open_btn.pack(side="left", padx=(0, 8))

        self.save_session_btn = ctk.CTkButton(
            sub_left,
            text="💾 Oturum Kaydet",
            command=self._save_session_json,
            fg_color="#334155",
            hover_color="#475569",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=26,
            width=118,
            corner_radius=6,
        )
        self.save_session_btn.pack(side="left", padx=(0, 4))

        self.load_session_btn = ctk.CTkButton(
            sub_left,
            text="📂 Oturum Yükle",
            command=self._load_session_json,
            fg_color="#334155",
            hover_color="#475569",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=26,
            width=114,
            corner_radius=6,
        )
        self.load_session_btn.pack(side="left")

        sub_right = ctk.CTkFrame(sub_bar, fg_color="transparent")
        sub_right.pack(side="right", padx=12, pady=5)

        ctk.CTkLabel(
            sub_right,
            text="Komuta Merkezi • Ortak Uzmanlık Görevlendirmesi (AFAD-AK + UMKE + İTFAİYE)",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(side="right")

    def _build_kpi_bar(self) -> None:
        kpi_row = ctk.CTkFrame(self, fg_color="transparent")
        kpi_row.pack(fill="x", padx=12, pady=(0, 6))

        for i in range(4):
            kpi_row.grid_columnconfigure(i, weight=1, uniform="kpi")

        self.kpi_nodes_val = self._create_kpi_card(
            kpi_row, 0, "AKTİF DÜĞÜM / KENAR", "—", CYAN_ACCENT
        )
        self.kpi_closed_val = self._create_kpi_card(
            kpi_row, 1, "KAPALI YOL / AKTİF İHBAR", "0 / 0", RED_ALERT
        )
        self.kpi_time_val = self._create_kpi_card(
            kpi_row, 2, "TAHMİNİ VARIŞ (ETA)", "—", NEON_GREEN
        )
        self.kpi_top_target_val = self._create_kpi_card(
            kpi_row, 3, "1. ÖNCELİKLİ HEDEF", "İhbar bekleniyor", AMBER_WARN
        )

    def _create_kpi_card(
        self,
        parent: ctk.CTkFrame,
        col: int,
        title: str,
        initial: str,
        accent: str,
    ) -> ctk.CTkLabel:
        card = ctk.CTkFrame(
            parent,
            fg_color=CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
            height=64,
        )
        padx = (0, 5) if col == 0 else ((5, 0) if col == 3 else 5)
        card.grid(row=0, column=col, sticky="ew", padx=padx)
        card.pack_propagate(False)

        ctk.CTkLabel(
            card,
            text=title,
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=12, pady=(8, 1))

        value_lbl = ctk.CTkLabel(
            card,
            text=initial,
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color=accent,
            anchor="w",
        )
        value_lbl.pack(fill="x", padx=12, pady=(0, 6))
        return value_lbl

    # ------------------------------------------------------------------
    # Sekmeler
    # ------------------------------------------------------------------
    def _build_tabs(self) -> None:
        self.tabview = ctk.CTkTabview(
            self,
            fg_color=BG_DARK,
            segmented_button_fg_color=CARD_BG,
            segmented_button_selected_color="#2563EB",
            segmented_button_selected_hover_color="#1D4ED8",
            segmented_button_unselected_color=CARD_BG,
            segmented_button_unselected_hover_color="#334155",
            text_color=TEXT_PRIMARY,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        self.tabview.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self.tab_map = self.tabview.add("Saha Haritası (Çevrimdışı Dinamik Rota)")
        self.tab_advisor = self.tabview.add("Komuta Danışmanı (TOPSIS + Random Forest)")

        self._build_map_tab()
        self._build_advisor_tab()

    # ------------------------------------------------------------------
    # Sekme 1: Saha Haritası + Kaydırılabilir Sağ Kontrol Paneli
    # ------------------------------------------------------------------
    def _build_map_tab(self) -> None:
        self.tab_map.grid_columnconfigure(0, weight=7)
        self.tab_map.grid_columnconfigure(1, weight=3, minsize=350)
        self.tab_map.grid_rowconfigure(0, weight=1)

        # Sol geniş harita kartı
        map_card = ctk.CTkFrame(
            self.tab_map,
            fg_color=CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        map_card.grid(row=0, column=0, sticky="nsew", padx=(4, 8), pady=4)

        # Temiz harita üst barı: sadece başlık + (+ / - / ↺)
        header = ctk.CTkFrame(map_card, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(6, 4))

        self.map_title_lbl = ctk.CTkLabel(
            header,
            text="Çevrimdışı Sokak Haritası",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.map_title_lbl.pack(side="left")

        zoom_bar = ctk.CTkFrame(header, fg_color="transparent")
        zoom_bar.pack(side="right")

        ctk.CTkButton(
            zoom_bar,
            text="+",
            command=lambda: self._zoom_by_factor(0.75),
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            height=28,
            width=34,
            corner_radius=6,
        ).pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            zoom_bar,
            text="−",
            command=lambda: self._zoom_by_factor(1.25),
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            height=28,
            width=34,
            corner_radius=6,
        ).pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            zoom_bar,
            text="↺",
            command=self._reset_zoom,
            fg_color="#334155",
            hover_color="#475569",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            height=28,
            width=34,
            corner_radius=6,
        ).pack(side="left")

        # Kenar boşluksuz, koyu zeminli tam ekran Matplotlib harita alanı
        self.map_fig = Figure(figsize=(8.0, 6.0), dpi=100, facecolor=BG_DARK)
        self.map_fig.patch.set_facecolor(BG_DARK)
        self.map_ax = self.map_fig.add_subplot(111)
        self.map_ax.set_facecolor(BG_DARK)
        self.map_fig.subplots_adjust(left=0.0, right=1.0, top=1.0, bottom=0.0)
        self.map_ax.set_position([0.0, 0.0, 1.0, 1.0])

        self.map_canvas = FigureCanvasTkAgg(self.map_fig, master=map_card)
        canvas_widget = self.map_canvas.get_tk_widget()
        canvas_widget.configure(bg=BG_DARK, highlightthickness=0, bd=0, cursor="crosshair")
        canvas_widget.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        # add="+" KRİTİK: Matplotlib'in kendi <Configure> resize handler'ını ezmeden ekle!
        canvas_widget.bind("<Configure>", self._on_canvas_resize, add="+")
        self.map_canvas.mpl_connect("scroll_event", self._on_map_scroll)
        self.map_canvas.mpl_connect("button_press_event", self._on_map_press)
        self.map_canvas.mpl_connect("motion_notify_event", self._on_map_motion)
        self.map_canvas.mpl_connect("button_release_event", self._on_map_release)

        # Sağ kontrol paneli — TAMAMI CTkScrollableFrame içinde (hiçbir şey kesilmez!)
        panel = ctk.CTkScrollableFrame(
            self.tab_map,
            fg_color=CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
            scrollbar_button_color="#334155",
            scrollbar_button_hover_color="#475569",
        )
        panel.grid(row=0, column=1, sticky="nsew", padx=(4, 4), pady=4)

        ctk.CTkLabel(
            panel,
            text="Saha Müdahale Kontrolleri",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(anchor="w", padx=10, pady=(6, 6))

        # 3 Net Harita Etkileşim Modu (aktif buton parlak mavi)
        self.mode_seg = ctk.CTkSegmentedButton(
            panel,
            values=["Ekip Seç", "+ İhbar Ekle", "Yol Kapat"],
            command=self._on_mode_changed,
            fg_color=BG_DARK,
            selected_color="#2563EB",
            selected_hover_color="#1D4ED8",
            unselected_color=BG_DARK,
            unselected_hover_color="#334155",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.mode_seg.set("Ekip Seç")
        self.mode_seg.pack(fill="x", padx=10, pady=(0, 8))

        # Algoritma seçici + Kapalı Yolları Temizle
        algo_row = ctk.CTkFrame(panel, fg_color="transparent")
        algo_row.pack(fill="x", padx=10, pady=(0, 6))

        self.algo_seg = ctk.CTkSegmentedButton(
            algo_row,
            values=["A*", "Dijkstra"],
            command=self._on_algo_changed,
            fg_color=BG_DARK,
            selected_color="#2563EB",
            selected_hover_color="#1D4ED8",
            unselected_color=BG_DARK,
            unselected_hover_color="#334155",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            width=115,
        )
        self.algo_seg.set("A*")
        self.algo_seg.pack(side="left")

        self.clear_closed_btn = ctk.CTkButton(
            algo_row,
            text="Kapalı Yolları Temizle",
            command=self._clear_closed_edges,
            fg_color="#334155",
            hover_color="#475569",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=28,
            corner_radius=6,
        )
        self.clear_closed_btn.pack(side="right", fill="x", expand=True, padx=(8, 0))

        # Ana Cadde Önceliği (Ağır Araç) Switch
        self.main_road_var = ctk.BooleanVar(value=True)
        self.main_road_switch = ctk.CTkSwitch(
            panel,
            text="Ana Cadde Önceliği (Ağır Araç)",
            variable=self.main_road_var,
            command=self._on_main_road_toggled,
            progress_color=NEON_GREEN,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.main_road_switch.pack(anchor="w", padx=10, pady=(4, 4))

        # Güvenli Alanları Göster Switch
        self.safe_zones_var = ctk.BooleanVar(value=True)
        self.safe_zones_switch = ctk.CTkSwitch(
            panel,
            text="Güvenli Alanları Göster",
            variable=self.safe_zones_var,
            command=self._on_safe_zones_toggled,
            progress_color="#10B981",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.safe_zones_switch.pack(anchor="w", padx=10, pady=(2, 10))

        # Aktif Enkaz İhbarları Bölümü
        inc_header = ctk.CTkFrame(panel, fg_color="transparent")
        inc_header.pack(fill="x", padx=10, pady=(2, 4))

        ctk.CTkLabel(
            inc_header,
            text="Aktif Enkaz İhbarları",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=ORANGE_HIGH,
        ).pack(side="left")

        self.clear_inc_btn = ctk.CTkButton(
            inc_header,
            text="Tümünü Temizle",
            command=self._clear_incidents,
            fg_color="#334155",
            hover_color="#475569",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            height=22,
            width=98,
            corner_radius=6,
        )
        self.clear_inc_btn.pack(side="right")

        self.incident_list_box = ctk.CTkFrame(
            panel,
            fg_color=BG_DARK,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        self.incident_list_box.pack(fill="x", padx=10, pady=(0, 6))

        # Tekil Düzenle / Sil buton satırı
        edit_row = ctk.CTkFrame(panel, fg_color="transparent")
        edit_row.pack(fill="x", padx=10, pady=(0, 6))

        self.edit_inc_btn = ctk.CTkButton(
            edit_row,
            text="Seçili İhbarı Düzenle",
            command=self._edit_selected_incident,
            fg_color="#334155",
            hover_color="#475569",
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=28,
            corner_radius=6,
        )
        self.edit_inc_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.del_inc_btn = ctk.CTkButton(
            edit_row,
            text="Seçili İhbarı Sil",
            command=self._delete_selected_incident,
            fg_color="#7F1D1D",
            hover_color="#991B1B",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            height=28,
            corner_radius=6,
        )
        self.del_inc_btn.pack(side="right", fill="x", expand=True, padx=(4, 0))

        # Uzmanlık bazlı görev tamamlama butonları (AK / UMKE / İTF)
        self.role_done_title = ctk.CTkLabel(
            panel,
            text="Görev Tamamlama (Aktif Hedef Yok)",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.role_done_title.pack(fill="x", padx=12, pady=(2, 3))

        role_done_row = ctk.CTkFrame(panel, fg_color="transparent")
        role_done_row.pack(fill="x", padx=10, pady=(0, 10))
        self.role_complete_btns: Dict[str, ctk.CTkButton] = {}
        role_specs = [
            ("Arama-Kurtarma", "✓ AK Bitti"),
            ("Sağlık (UMKE)", "✓ UMKE Bitti"),
            ("İtfaiye / Ağır Araç", "✓ İTF Bitti"),
        ]
        for idx, (r_key, r_text) in enumerate(role_specs):
            btn = ctk.CTkButton(
                role_done_row,
                text=r_text,
                command=lambda rk=r_key: self._complete_role_for_selected_target(rk),
                fg_color="#1E293B",
                hover_color="#166534",
                text_color="#64748B",
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                height=32,
                corner_radius=7,
                state="disabled",
            )
            pad_l = 0 if idx == 0 else 3
            pad_r = 0 if idx == len(role_specs) - 1 else 3
            btn.pack(side="left", fill="x", expand=True, padx=(pad_l, pad_r))
            self.role_complete_btns[r_key] = btn

        # Rota & ETA Özeti Kartı
        comp_card = ctk.CTkFrame(
            panel,
            fg_color=CARD_ALT,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        comp_card.pack(fill="x", padx=10, pady=(0, 10))

        ctk.CTkLabel(
            comp_card,
            text="Rota & Tahmini Varış (25 km/sa)",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=CYAN_ACCENT,
        ).pack(anchor="w", padx=10, pady=(8, 4))

        self.route_comp_lbl = ctk.CTkLabel(
            comp_card,
            text="1) Ekip Seç ile başlangıç belirleyin\n2) + İhbar Ekle veya ⚡ Tatbikat / Simülasyon kullanın.",
            justify="left",
            wraplength=310,
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=TEXT_PRIMARY,
        )
        self.route_comp_lbl.pack(anchor="w", padx=10, pady=(0, 8))

        # Canlı Olay Günlüğü
        ctk.CTkLabel(
            panel,
            text="Canlı Olay Günlüğü",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=10, pady=(0, 4))

        self.log_box = ctk.CTkTextbox(
            panel,
            fg_color=BG_DARK,
            text_color="#CBD5E1",
            border_width=1,
            border_color=BORDER_COLOR,
            font=ctk.CTkFont(family="Consolas", size=11),
            corner_radius=8,
            height=150,
            wrap="word",
        )
        self.log_box.pack(fill="x", padx=10, pady=(0, 10))
        self.log_box.configure(state="disabled")

    # ------------------------------------------------------------------
    # Sekme 2: Sade ve Kaydırılabilir Komuta Danışmanı
    # ------------------------------------------------------------------
    def _build_advisor_tab(self) -> None:
        self.tab_advisor.grid_columnconfigure(0, weight=5)
        self.tab_advisor.grid_columnconfigure(1, weight=5)
        self.tab_advisor.grid_rowconfigure(0, weight=0)
        self.tab_advisor.grid_rowconfigure(1, weight=1)

        top_switch = ctk.CTkFrame(self.tab_advisor, fg_color="transparent")
        top_switch.grid(row=0, column=0, columnspan=2, sticky="ew", padx=6, pady=(4, 4))

        ctk.CTkLabel(
            top_switch,
            text="Veri Görünümü:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(side="left", padx=(4, 10))

        self.advisor_view_seg = ctk.CTkSegmentedButton(
            top_switch,
            values=["Aktif Enkaz İhbarları", "Bölge Geneli (200 Mahalle)"],
            command=self._on_advisor_view_changed,
            fg_color=CARD_BG,
            selected_color="#2563EB",
            selected_hover_color="#1D4ED8",
            unselected_color=CARD_BG,
            unselected_hover_color="#334155",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.advisor_view_seg.set("Aktif Enkaz İhbarları")
        self.advisor_view_seg.pack(side="left")

        self.disagreement_count_lbl = ctk.CTkLabel(
            top_switch,
            text="⚠ Uyuşmazlık: 0",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=AMBER_WARN,
        )
        self.disagreement_count_lbl.pack(side="right", padx=8)

        # Sol: Sıralı Tablo
        table_card = ctk.CTkFrame(
            self.tab_advisor,
            fg_color=CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        table_card.grid(row=1, column=0, sticky="nsew", padx=(4, 8), pady=4)

        self.advisor_table_title = ctk.CTkLabel(
            table_card,
            text="Aktif Enkaz İhbarları Öncelik Listesi",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.advisor_table_title.pack(anchor="w", padx=12, pady=(10, 6))

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Dark.Treeview",
            background=BG_DARK,
            foreground=TEXT_PRIMARY,
            fieldbackground=BG_DARK,
            borderwidth=0,
            rowheight=30,
            font=("Segoe UI", 10),
        )
        style.configure(
            "Dark.Treeview.Heading",
            background="#1E293B",
            foreground=CYAN_ACCENT,
            borderwidth=1,
            relief="flat",
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "Dark.Treeview",
            background=[("selected", "#2563EB")],
            foreground=[("selected", "#FFFFFF")],
        )

        tree_wrap = ctk.CTkFrame(table_card, fg_color=BG_DARK, corner_radius=8)
        tree_wrap.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        cols = ("sira", "mahalle", "topsis", "ml", "ekipler", "uyusmazlik")
        self.tree = ttk.Treeview(
            tree_wrap,
            columns=cols,
            show="headings",
            style="Dark.Treeview",
            selectmode="browse",
        )
        self.tree.heading("sira", text="Öncelik")
        self.tree.heading("mahalle", text="Hedef / Mahalle")
        self.tree.heading("topsis", text="TOPSIS")
        self.tree.heading("ml", text="ML Sınıfı")
        self.tree.heading("ekipler", text="Atanan Ekipler / Durum")
        self.tree.heading("uyusmazlik", text="Durum")

        self.tree.column("sira", width=66, anchor="center")
        self.tree.column("mahalle", width=155, anchor="w")
        self.tree.column("topsis", width=62, anchor="center")
        self.tree.column("ml", width=72, anchor="center")
        self.tree.column("ekipler", width=148, anchor="w")
        self.tree.column("uyusmazlik", width=96, anchor="center")

        self.tree.tag_configure("warn", background="#2A1F14", foreground="#FCD34D")
        self.tree.tag_configure("normal", background=BG_DARK, foreground=TEXT_PRIMARY)

        yscroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_advisor_row_selected)

        # Sağ Kolon: Geniş Kaydırılabilir Karar Kartı + Kompakt Özellik Önemleri Grafiği
        right_col = ctk.CTkFrame(self.tab_advisor, fg_color="transparent")
        right_col.grid(row=1, column=1, sticky="nsew", padx=(4, 4), pady=4)
        right_col.grid_rowconfigure(0, weight=1)
        right_col.grid_rowconfigure(1, weight=0)
        right_col.grid_columnconfigure(0, weight=1)

        self.detail_card = ctk.CTkScrollableFrame(
            right_col,
            fg_color=CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
            scrollbar_button_color="#334155",
            scrollbar_button_hover_color="#475569",
        )
        self.detail_card.grid(row=0, column=0, sticky="nsew", pady=(0, 8))

        badge_row = ctk.CTkFrame(self.detail_card, fg_color="transparent")
        badge_row.pack(fill="x", padx=10, pady=(6, 6))

        self.urgency_badge = ctk.CTkLabel(
            badge_row,
            text="BEKLENİYOR",
            fg_color="#334155",
            text_color="#FFFFFF",
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            width=108,
            height=34,
        )
        self.urgency_badge.pack(side="left", padx=(0, 12))

        title_wrap = ctk.CTkFrame(badge_row, fg_color="transparent")
        title_wrap.pack(side="left", fill="x", expand=True)

        self.detail_name_lbl = ctk.CTkLabel(
            title_wrap,
            text="Aktif Enkaz İhbarı Yok",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
            wraplength=390,
            justify="left",
        )
        self.detail_name_lbl.pack(anchor="w")

        self.detail_sub_lbl = ctk.CTkLabel(
            title_wrap,
            text="Haritadan '+ İhbar Ekle' veya '⚡ Tatbikat / Simülasyon' kullanın.",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
            anchor="w",
            wraplength=390,
            justify="left",
        )
        self.detail_sub_lbl.pack(anchor="w")

        self.action_lbl = ctk.CTkLabel(
            self.detail_card,
            text="",
            justify="left",
            wraplength=510,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=CYAN_ACCENT,
        )
        self.action_lbl.pack(anchor="w", padx=10, pady=(2, 8))

        stat_grid = ctk.CTkFrame(self.detail_card, fg_color="transparent")
        stat_grid.pack(fill="x", padx=10, pady=(0, 8))
        for i in range(4):
            stat_grid.grid_columnconfigure(i, weight=1, uniform="stat")

        self.stat_nufus = self._create_mini_stat(stat_grid, 0, "NÜFUS", "—")
        self.stat_hasar = self._create_mini_stat(stat_grid, 1, "HASAR", "—")
        self.stat_erisim = self._create_mini_stat(stat_grid, 2, "ULAŞIM", "—")
        self.stat_bina = self._create_mini_stat(stat_grid, 3, "BİNA YAŞI", "—")

        self.advisor_team_box = ctk.CTkFrame(
            self.detail_card,
            fg_color=BG_DARK,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        self.advisor_team_box.pack(fill="x", padx=10, pady=(0, 8))

        ctk.CTkLabel(
            self.advisor_team_box,
            text="Saha Ekip Durumu",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=CYAN_ACCENT,
            anchor="w",
        ).pack(anchor="w", padx=10, pady=(6, 2))

        self.advisor_team_lbl = ctk.CTkLabel(
            self.advisor_team_box,
            text="• Henüz aktif hedef ataması yok.",
            justify="left",
            wraplength=490,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.advisor_team_lbl.pack(anchor="w", padx=10, pady=(0, 7))

        self.reason_box = ctk.CTkFrame(
            self.detail_card,
            fg_color=CARD_ALT,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        self.reason_box.pack(fill="x", padx=10, pady=(0, 8))

        self.reason_title_lbl = ctk.CTkLabel(
            self.reason_box,
            text="TOPSIS vs. Yapay Zeka (ML) Gerekçesi",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=NEON_GREEN,
            anchor="w",
            wraplength=490,
            justify="left",
        )
        self.reason_title_lbl.pack(anchor="w", padx=10, pady=(8, 4))

        self.reason_bullets_lbl = ctk.CTkLabel(
            self.reason_box,
            text="• Henüz aktif enkaz ihbarı yok.",
            justify="left",
            wraplength=490,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_PRIMARY,
        )
        self.reason_bullets_lbl.pack(anchor="w", padx=10, pady=(0, 8))

        chart_card = ctk.CTkFrame(
            right_col,
            fg_color=CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
            height=180,
        )
        chart_card.grid(row=1, column=0, sticky="ew")
        chart_card.pack_propagate(False)

        self.fi_fig = Figure(figsize=(5.4, 1.75), dpi=100, facecolor=CARD_BG)
        self.fi_ax = self.fi_fig.add_subplot(111)
        self.fi_canvas = FigureCanvasTkAgg(self.fi_fig, master=chart_card)
        self.fi_canvas.get_tk_widget().pack(fill="both", expand=True, padx=6, pady=4)
        self._draw_feature_importance_chart()

    def _create_mini_stat(
        self, parent: ctk.CTkFrame, col: int, title: str, initial: str
    ) -> ctk.CTkLabel:
        box = ctk.CTkFrame(
            parent,
            fg_color=BG_DARK,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_COLOR,
            height=52,
        )
        padx = (0, 3) if col == 0 else ((3, 0) if col == 3 else 3)
        box.grid(row=0, column=col, sticky="ew", padx=padx)
        box.pack_propagate(False)

        ctk.CTkLabel(
            box,
            text=title,
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=8, pady=(5, 0))

        val = ctk.CTkLabel(
            box,
            text=initial,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        val.pack(anchor="w", padx=8, pady=(0, 4))
        return val

    # ------------------------------------------------------------------
    # Hibrit Bağlantı Kontrolü & Canlı Rasathane Penceresi
    # ------------------------------------------------------------------
    def _check_connectivity_async(self, manual: bool = False) -> None:
        if manual:
            self.conn_badge_lbl.configure(text="● KONTROL EDİLİYOR…", text_color=CYAN_ACCENT)

        def _worker() -> None:
            is_online = check_internet_connectivity(timeout=3.0)
            try:
                if self.winfo_exists():
                    self.after(0, lambda: self._apply_connectivity_badge(is_online, log=manual))
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_connectivity_badge(self, is_online: bool, log: bool = False) -> None:
        if not self.winfo_exists():
            return
        if is_online:
            self.conn_badge.configure(fg_color="#064E3B", border_color=NEON_GREEN)
            self.conn_badge_lbl.configure(text="● ÇEVRİMİÇİ (HİBRİT)", text_color="#6EE7B7")
            if log:
                self._log("Bağlantı kontrolü: ÇEVRİMİÇİ (Hibrit mod aktif).")
        else:
            self.conn_badge.configure(fg_color="#1E293B", border_color=AMBER_WARN)
            self.conn_badge_lbl.configure(text="● ÇEVRİMDIŞI MOD", text_color="#FCD34D")
            if log:
                self._log("Bağlantı kontrolü: İnternet yok — çevrimdışı saha modu aktif.")

    def _open_earthquakes_window(self) -> None:
        EarthquakesWindow(self)

    # ------------------------------------------------------------------
    # İnternetsiz Yerel Ağ (LAN) Sunucusu Köprüsü
    # ------------------------------------------------------------------
    def _on_close(self) -> None:
        self._cancel_demo_timer()
        if self.lan_server is not None:
            self.lan_server.stop()
        self.destroy()

    def _refresh_lan_snapshot(self) -> None:
        """LAN web arayüzleri (/ekip ve /gonullu) için thread-safe durum kopyası üretir."""
        self._lan_snapshot = {
            "region": self.current_region,
            "region_display": REGION_KEY_TO_DISPLAY.get(self.current_region, self.current_region),
            "teams": dict(self.teams),
            "team_statuses": dict(self.team_statuses),
            "closed_count": len(self.closed_edges),
            "safe_zones": list(self.safe_zones),
            "locations": [
                {
                    "name": str(lbl["name"]),
                    "lat": float(lbl["lat"]),
                    "lon": float(lbl["lon"]),
                }
                for lbl in self.map_labels
            ],
            "unreachable_teams": sorted(self.unreachable_teams),
            "has_unreachable_route": bool(self.has_unreachable_route),
            "incidents": [
                {
                    "hedef_no": int(r["hedef_no"]),
                    "mahalle_adi": str(r["mahalle_adi"]),
                    "ml_sinifi": str(r["ml_tahmin_sinifi"]),
                    "topsis_skoru": float(r["topsis_skoru"]),
                }
                for r in self.scored_incidents
            ],
            "assignments": [
                {
                    "team": str(a["team"]),
                    "hedef_no": int(a["hedef_no"]),
                    "target_name": str(a["target_name"]),
                    "length_m": float(a["route"]["total_length_m"]),
                    "eta": _format_eta(float(a["route"]["total_length_m"])),
                    "street_summary": str(a.get("street_summary", "")),
                }
                for a in self.assignments
            ],
            "support_assignments": [
                {
                    "team": str(s["team"]),
                    "support_label": str(s.get("support_label", s["support_target_team"])),
                    "length_m": float(s["route"]["total_length_m"]),
                    "eta": _format_eta(float(s["route"]["total_length_m"])),
                    "street_summary": str(s.get("street_summary", "")),
                }
                for s in self.support_assignments
            ],
        }

    def _enqueue_lan_action(self, action: Dict[str, Any]) -> None:
        if self.winfo_exists():
            self.after(0, lambda: self._handle_lan_action(action))

    def _handle_lan_action(self, action: Dict[str, Any]) -> None:
        if not self.winfo_exists() or self.graph is None:
            return
        act_type = action.get("type")
        if act_type == "team_status":
            team = str(action.get("team", ""))
            status = str(action.get("status", ""))
            if team in self.teams and self.teams.get(team) is None:
                self._log(
                    f"📡 [LAN] {team} henüz haritada konumlandırılmadığı için durum isteği reddedildi."
                )
                return
            if team in self.teams and status in TEAM_STATUS_CHOICES:
                if status == "Müsait":
                    prev_asgn = next((a for a in self.assignments if a["team"] == team), None)
                    if prev_asgn is not None:
                        self._manual_released_targets[team] = int(prev_asgn["target_id"])
                    self._support_priority_teams.add(team)
                self.team_statuses[team] = status
                self._sync_team_status_menu()
                if status == "Destek Gerekli":
                    self._log(f"📡 [LAN] 🚨 {team} telefonundan DESTEK GEREKLİ bildirildi!")
                else:
                    self._log(f"📡 [LAN] {team} durumu güncellendi: {status}.")
                self._recalculate_routes(keep_old=False)
        elif act_type == "complete_task":
            team = str(action.get("team", ""))
            if team in self.teams:
                if self.teams.get(team) is None:
                    self._log(
                        f"📡 [LAN] {team} henüz haritada konumlandırılmadığı için tamamlama isteği reddedildi."
                    )
                    return
                self._complete_team_role(team)
        elif act_type == "report_road":
            self._handle_lan_road_report(action)
        elif act_type == "add_report":
            selected_loc = str(action.get("selected_location", "")).strip()
            custom_note = str(action.get("mahalle_adi", "")).strip()
            if selected_loc and custom_note and selected_loc.lower() not in custom_note.lower():
                name = f"{selected_loc} — {custom_note}"
            elif custom_note:
                name = custom_note
            elif selected_loc:
                name = selected_loc
            else:
                name = "Gönüllü Saha İhbarı"

            damage = str(action.get("hasar_durumu_lbl", "Ağır"))
            trapped = str(action.get("mahsur_kisi_lbl", "Orta (5-20)"))
            access = str(action.get("ulasim_durumu_lbl", "Kısmen Zor"))
            building = str(action.get("bina_durumu_lbl", "Eski / Riskli Bina"))
            if damage not in DAMAGE_TO_NUM:
                damage = "Ağır"
            if trapped not in TRAPPED_TO_NUM:
                trapped = "Orta (5-20)"
            if access not in ACCESS_TO_NUM:
                access = "Kısmen Zor"
            if building not in BUILDING_TO_NUM:
                building = "Eski / Riskli Bina"

            raw_req = action.get("gerekli_ekipler")
            if isinstance(raw_req, list):
                req_teams = [str(t) for t in raw_req if str(t) in TEAM_TYPE_CONFIG]
            else:
                req_teams = []
            if not req_teams:
                req_teams = ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"]

            # Seçilen cadde/mahalle koordinatı varsa doğrudan en yakın yol düğümüne yerleştir
            target_nid: Optional[int] = None
            raw_lat = action.get("lat")
            raw_lon = action.get("lon")
            if raw_lat is not None and raw_lon is not None:
                try:
                    target_nid = self._nearest_node(float(raw_lon), float(raw_lat))
                except (TypeError, ValueError):
                    target_nid = None
            if target_nid is None:
                target_nid = self._node_for_report_name(selected_loc or name)
            self._add_incident_record(
                target_nid,
                {
                    "mahalle_adi": name,
                    "gerekli_ekipler": req_teams,
                    **_field_choices_to_features(damage, trapped, access, building),
                },
            )
            self._log(f"📡 [LAN] Gönüllü ekranından yeni ihbar alındı: {name} ({damage}).")

    def _handle_lan_road_report(self, action: Dict[str, Any]) -> None:
        """Gönüllü web ekranından gelen kapalı yol / çökme bildirimini haritada işler."""
        if self.graph is None or len(self.edge_list) == 0:
            return
        selected_loc = str(action.get("selected_location", "")).strip()
        note = str(action.get("note", "")).strip()
        raw_lat = action.get("lat")
        raw_lon = action.get("lon")
        lon_val: Optional[float] = None
        lat_val: Optional[float] = None
        if raw_lat is not None and raw_lon is not None:
            try:
                lat_val = float(raw_lat)
                lon_val = float(raw_lon)
            except (TypeError, ValueError):
                lat_val = None
                lon_val = None
        if (lon_val is None or lat_val is None) and selected_loc:
            low = selected_loc.lower()
            for lbl in self.map_labels:
                if lbl["name"].lower() == low or low in lbl["name"].lower():
                    lon_val = float(lbl["lon"])
                    lat_val = float(lbl["lat"])
                    break
        if lon_val is None or lat_val is None:
            # Koordinat eşleşmediyse bölge merkezine en yakın kenarı kullan
            center_nid = self._center_node_of_region()
            lon_val = float(self.graph.nodes[center_nid]["x"])
            lat_val = float(self.graph.nodes[center_nid]["y"])

        u, v, k = self._nearest_edge(lon_val, lat_val)
        closed_set = set(self.closed_edges)
        added = False
        if (u, v, k) not in closed_set:
            self.closed_edges.append((u, v, k))
            closed_set.add((u, v, k))
            added = True
        if self.graph.has_edge(v, u):
            for rk in self.graph[v][u].keys():
                rev = (v, u, int(rk))
                if rev not in closed_set:
                    self.closed_edges.append(rev)
                    closed_set.add(rev)
                    added = True

        save_closed_edges(self.closed_edges, region=self.current_region)
        road_label = selected_loc or f"Kenar {u}->{v}"
        note_suffix = f" ({note})" if note else ""
        if added:
            self._log(f"[LAN-GÖNÜLLÜ] Kapalı yol bildirildi: {road_label}{note_suffix}")
        else:
            self._log(f"[LAN-GÖNÜLLÜ] Kapalı yol teyit edildi (zaten kapalı): {road_label}{note_suffix}")
        self._recalculate_routes(keep_old=True)

    def _node_for_report_name(self, name: str) -> int:
        low = name.lower()
        for lbl in self.map_labels:
            if lbl["name"].lower() in low or low in lbl["name"].lower():
                return self._nearest_node(float(lbl["lon"]), float(lbl["lat"]))
        # Eşleşme yoksa merkezden hafif ofsetli erişilebilir bir düğüm seç
        assert self.graph is not None
        largest_scc = max(nx.strongly_connected_components(self.graph), key=len)
        sub_nodes = sorted(largest_scc)
        idx = (len(self.incidents) * 37 + 19) % len(sub_nodes)
        return int(sub_nodes[idx])

    def _show_lan_dialog(self) -> None:
        if self.lan_server is not None and self.lan_server.is_running:
            LanInfoDialog(
                self,
                self.lan_server.host_ip,
                self.lan_server.port,
                team_pin=self.lan_server.team_pin,
            )

    def _toggle_lan_server(self) -> None:
        if self.lan_server is not None and self.lan_server.is_running:
            self.lan_server.stop()
            self.lan_server = None
            self.lan_btn.configure(
                text="📡 Yerel Ağ (LAN): Kapalı",
                fg_color="#334155",
                hover_color="#475569",
                text_color=TEXT_PRIMARY,
            )
            self.lan_open_btn.configure(state="disabled")
            self._log("📡 Yerel Ağ (LAN) sunucusu kapatıldı.")
            return

        self._refresh_lan_snapshot()
        srv = LanCommandServer(
            get_state_fn=lambda: self._lan_snapshot,
            on_action_fn=self._enqueue_lan_action,
            port=8080,
        )
        port = srv.start()
        self.lan_server = srv
        self.lan_btn.configure(
            text=f"📡 LAN AÇIK (:{port})",
            fg_color="#065F46",
            hover_color="#047857",
            text_color="#6EE7B7",
        )
        self.lan_open_btn.configure(state="normal")
        ip = srv.host_ip
        self._log(
            f"📡 Yerel Ağ (LAN) başlatıldı — Ekip: http://{ip}:{port}/ekip | "
            f"Gönüllü: http://{ip}:{port}/gonullu"
        )
        if not self._headless_smoke:
            self._show_lan_dialog()

    # ------------------------------------------------------------------
    # Çoklu Ekip Yönetimi & Bölge Oturum Hafızası
    # ------------------------------------------------------------------
    def _team_code(self) -> str:
        return self.active_team

    def _team_color(self, team_code: str) -> str:
        ttype = self.team_types.get(team_code)
        if ttype in TEAM_TYPE_CONFIG:
            return TEAM_TYPE_CONFIG[ttype]["color"]
        codes = list(self.teams.keys())
        idx = codes.index(team_code) if team_code in codes else 0
        return TEAM_COLORS[idx % len(TEAM_COLORS)]

    def _is_readonly(self) -> bool:
        return False

    def _apply_role_permissions(self) -> None:
        return

    def _sync_team_menu(self) -> None:
        codes = list(self.teams.keys())
        if self.active_team not in self.teams:
            self.active_team = codes[0]
        self.team_menu.configure(values=codes)
        self.team_var.set(self.active_team)
        self._sync_team_status_menu()

    def _sync_team_status_menu(self) -> None:
        st = self.team_statuses.get(self.active_team, "Müsait")
        self.team_status_var.set(st)
        color = RED_ALERT if st == "Destek Gerekli" else (AMBER_WARN if st == "Müdahalede" else (NEON_GREEN if st == "Yolda" else TEXT_PRIMARY))
        self.team_status_menu.configure(text_color=color)

    def _on_team_status_changed(self, status: str) -> None:
        if status == "Müsait":
            prev_asgn = next(
                (a for a in self.assignments if a["team"] == self.active_team), None
            )
            if prev_asgn is not None:
                self._manual_released_targets[self.active_team] = int(prev_asgn["target_id"])
            self._support_priority_teams.add(self.active_team)
        self.team_statuses[self.active_team] = status
        self._sync_team_status_menu()
        if status == "Destek Gerekli":
            self._log(f"🚨 ACİL DURUM: {self.active_team} için DESTEK GEREKLİ bildirildi!")
        elif status == "Müsait":
            self._log(
                f"{self.active_team} Müsait yapıldı — mevcut hedef bağından serbest bırakıldı."
            )
        else:
            self._log(f"{self.active_team} durumu güncellendi: {status}.")
        self._recalculate_routes(keep_old=False)

    def _on_team_selected(self, team_code: str) -> None:
        self.active_team = team_code
        self._sync_team_status_menu()
        self._update_kpis()
        self._update_complete_button()
        self._refresh_incident_panel()
        self._redraw_map()
        self._log(f"Aktif ekip seçildi: {team_code}.")

    def _create_team_of_type(self, team_type: str) -> str:
        cfg = TEAM_TYPE_CONFIG.get(team_type, TEAM_TYPE_CONFIG[DEFAULT_TEAM_TYPE])
        prefix = cfg["prefix"]
        n = 1
        while f"{prefix}-{n:02d}" in self.teams:
            n += 1
        new_code = f"{prefix}-{n:02d}"
        self.teams[new_code] = None
        self.team_types[new_code] = team_type
        self.team_statuses[new_code] = "Müsait"
        self.active_team = new_code
        self._sync_team_menu()
        self.mode_seg.set("Ekip Seç")
        self._on_mode_changed("Ekip Seç")
        self._log(
            f"+ Yeni ekip oluşturuldu: {new_code} ({team_type}). Haritada tıklayarak konumlandırın."
        )
        return new_code

    def _add_new_team(self) -> None:
        if self._is_readonly():
            return
        dlg = AddTeamDialog(self)
        self.wait_window(dlg)
        if dlg.result is None:
            return
        self._create_team_of_type(dlg.result)

    def _save_current_region_state(self) -> None:
        """Aktif bölgenin ekipler, tipler, durumlar, ihbarlar, kapalı yollar ve görünümünü saklar."""
        self.region_states[self.current_region] = {
            "teams": dict(self.teams),
            "team_types": dict(self.team_types),
            "team_statuses": dict(self.team_statuses),
            "active_team": self.active_team,
            "closed_edges": list(self.closed_edges),
            "incidents": [dict(i) for i in self.incidents],
            "completed_incidents": [dict(c) for c in self.completed_incidents],
            "selected_incident_id": self.selected_incident_id,
            "old_primary_route": self.old_primary_route,
            "epicenters": [dict(e) for e in self.epicenters],
            "view_xlim": self.view_xlim,
            "view_ylim": self.view_ylim,
        }

    def _log(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"[{ts}] {message}\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _cancel_demo_timer(self) -> None:
        if self._demo_after_id is not None:
            try:
                self.after_cancel(self._demo_after_id)
            except Exception:
                pass
            self._demo_after_id = None

    def _load_offline_basemap_and_labels(self, region: str) -> None:
        cfg = get_region_config(region)

        if region in self._basemap_cache:
            self.basemap_img, self.basemap_extent = self._basemap_cache[region]
        else:
            png_path: Path = cfg["basemap_png_path"]
            meta_path: Path = cfg["basemap_meta_path"]
            if png_path.exists() and meta_path.exists():
                with Image.open(png_path) as im:
                    img_arr = np.asarray(im.convert("RGB"))
                with meta_path.open("r", encoding="utf-8") as f:
                    meta = json.load(f)
                extent = [float(v) for v in meta["extent"]]
                self._basemap_cache[region] = (img_arr, extent)
            else:
                self._basemap_cache[region] = (None, None)
            self.basemap_img, self.basemap_extent = self._basemap_cache[region]

        if region in self._labels_cache:
            self.map_labels = self._labels_cache[region]
        else:
            labels_path: Path = cfg["labels_path"]
            if labels_path.exists():
                with labels_path.open("r", encoding="utf-8") as f:
                    self._labels_cache[region] = json.load(f)
            else:
                self._labels_cache[region] = []
            self.map_labels = self._labels_cache[region]

    def _on_region_selected(self, display_name: str) -> None:
        region_key = REGION_DISPLAY_TO_KEY[display_name]
        if region_key != self.current_region:
            self._save_current_region_state()
            self._load_region(region_key)

    def _load_region(self, region: str, initial: bool = False) -> None:
        """Bölgeyi yükler: oturumda daha önce çalışıldıysa geri yükler, ilk kez açılıyorsa temiz başlar."""
        self._cancel_demo_timer()
        self.current_region = region
        self.graph = load_graph(region=region)

        saved = self.region_states.get(region)
        if saved is not None:
            self.teams = dict(saved["teams"])
            self.team_types = dict(
                saved.get("team_types", {k: DEFAULT_TEAM_TYPE for k in self.teams})
            )
            self.team_statuses = dict(saved.get("team_statuses", {k: "Müsait" for k in self.teams}))
            self.active_team = str(saved["active_team"])
            self.closed_edges = list(saved["closed_edges"])
            self.incidents = [dict(i) for i in saved["incidents"]]
            self.completed_incidents = [dict(c) for c in saved["completed_incidents"]]
            self.selected_incident_id = saved["selected_incident_id"]
            self.old_primary_route = saved["old_primary_route"]
            self.epicenters = [dict(e) for e in saved.get("epicenters", [])]
            self.view_xlim = saved["view_xlim"]
            self.view_ylim = saved["view_ylim"]
            save_closed_edges(self.closed_edges, region=region)
        else:
            self.teams = {DEFAULT_TEAM_CODE: None}
            self.team_types = {DEFAULT_TEAM_CODE: DEFAULT_TEAM_TYPE}
            self.team_statuses = {DEFAULT_TEAM_CODE: "Müsait"}
            self.active_team = DEFAULT_TEAM_CODE
            self.closed_edges = []
            self.incidents = []
            self.completed_incidents = []
            self.selected_incident_id = None
            self.old_primary_route = None
            self.epicenters = []
            self.view_xlim = None
            self.view_ylim = None
            save_closed_edges([], region=region)

        self._picking_epicenter = False
        self._support_priority_teams.clear()
        self._manual_released_targets.clear()
        self._sync_team_menu()
        self.assignments = []
        self.support_assignments = []
        self.primary_assignment = None
        self.scored_incidents = []
        self.incident_explanations = []
        self.primary_route = None
        self.continuation_routes = []
        self.last_route_ms = None

        self._load_offline_basemap_and_labels(region)
        self._precompute_graph_geometry()
        self._compute_safe_zones(region)
        self.region_eval_df, self.region_explanations = analyze_region(self.current_region)
        self._rescore_active_incidents()
        self._recalculate_routes(keep_old=False)
        self._apply_role_permissions()

        display_name = REGION_KEY_TO_DISPLAY[region]
        self.map_title_lbl.configure(text=f"Çevrimdışı Harita — {display_name}")
        if initial:
            self._log(
                f"Çevrimdışı mod hazır ({display_name}). Başlamak için 'Ekip Seç' + '+ İhbar Ekle' kullanın."
            )
        elif saved is not None:
            self._log(
                f"Bölge geri yüklendi: {display_name} "
                f"({len(self.incidents)} ihbar, {len(self.closed_edges)} kapalı yol)."
            )
        else:
            self._log(f"Bölge değiştirildi: {display_name} (temiz harita).")

    def _precompute_graph_geometry(self) -> None:
        assert self.graph is not None
        nodes = list(self.graph.nodes(data=True))
        self.node_ids = np.array([int(n) for n, _ in nodes], dtype=np.int64)
        self.node_xy = np.array(
            [[float(d["x"]), float(d["y"])] for _, d in nodes], dtype=float
        )

        edge_list: List[Tuple[int, int, int]] = []
        segments: List[List[Tuple[float, float]]] = []
        midpoints: List[Tuple[float, float]] = []

        for u, v, k in self.graph.edges(keys=True):
            x1, y1 = float(self.graph.nodes[u]["x"]), float(self.graph.nodes[u]["y"])
            x2, y2 = float(self.graph.nodes[v]["x"]), float(self.graph.nodes[v]["y"])
            edge_list.append((int(u), int(v), int(k)))
            segments.append([(x1, y1), (x2, y2)])
            midpoints.append(((x1 + x2) * 0.5, (y1 + y2) * 0.5))

        self.edge_list = edge_list
        self.edge_segments = np.array(segments, dtype=float)
        self.edge_midpoints = np.array(midpoints, dtype=float)

        if self.basemap_extent is not None:
            self.full_xlim = (self.basemap_extent[0], self.basemap_extent[1])
            self.full_ylim = (self.basemap_extent[2], self.basemap_extent[3])
        elif len(self.node_xy) > 0:
            xmin, ymin = self.node_xy.min(axis=0)
            xmax, ymax = self.node_xy.max(axis=0)
            self.full_xlim = (float(xmin), float(xmax))
            self.full_ylim = (float(ymin), float(ymax))

    def _compute_safe_zones(self, region: str) -> None:
        """Seçili bölge için harita sınırları içinde 4 güvenli toplanma alanı noktası oluşturur."""
        if self.full_xlim is None or self.full_ylim is None:
            self.safe_zones = []
            return
        x0, x1 = self.full_xlim
        y0, y1 = self.full_ylim
        templates = SAFE_ASSEMBLY_TEMPLATES.get(region, [])
        self.safe_zones = [
            {
                "name": name,
                "lon": x0 + (x1 - x0) * rx,
                "lat": y0 + (y1 - y0) * ry,
            }
            for name, rx, ry in templates
        ]

    def _on_safe_zones_toggled(self) -> None:
        self.show_safe_zones = bool(self.safe_zones_var.get())
        self._redraw_map()

    def _update_kpis(self) -> None:
        if self.graph is not None:
            self.kpi_nodes_val.configure(
                text=f"{self.graph.number_of_nodes()} / {self.graph.number_of_edges()}"
            )
        self.kpi_closed_val.configure(
            text=f"{len(self.closed_edges)} / {len(self.scored_incidents)}"
        )
        active_asgn = self._get_active_team_assignment()
        if active_asgn is not None:
            m = float(active_asgn["route"]["total_length_m"])
            self.kpi_time_val.configure(text=f"{_format_eta(m)} ({m / 1000.0:.2f} km)")
        elif self.primary_route is not None:
            self.kpi_time_val.configure(text="Görev yok")
        else:
            self.kpi_time_val.configure(text="—")

        if self.scored_incidents:
            top = self.scored_incidents[0]
            label = f"HEDEF 1: {top['mahalle_adi']}"
            self.kpi_top_target_val.configure(text=_truncate(label, 24))
        else:
            self.kpi_top_target_val.configure(text="İhbar bekleniyor")
        self._refresh_lan_snapshot()

    # ------------------------------------------------------------------
    # Dinamik Enkaz İhbarı Puanlama, Düzenleme, Silme ve Tamamlama
    # ------------------------------------------------------------------
    def _rescore_active_incidents(self) -> None:
        if not self.incidents:
            self.scored_incidents = []
            self.incident_explanations = []
            self.selected_incident_id = None
            self._refresh_incident_panel()
            self._refresh_advisor_view()
            return

        region_ref = self.full_dataset_df[
            self.full_dataset_df["bolge"] == self.current_region
        ].copy()

        inc_df = pd.DataFrame(self.incidents)
        combined = pd.concat([region_ref, inc_df], ignore_index=True)
        evaluated_all = evaluate_neighborhoods(combined, model_bundle=self.model_bundle)

        active_ids = set(inc_df["mahalle_id"].tolist())
        active_eval = (
            evaluated_all[evaluated_all["mahalle_id"].isin(active_ids)]
            .sort_values(["topsis_skoru", "hasar_ihbari"], ascending=[False, False])
            .reset_index(drop=True)
        )

        inc_by_id = {int(i["mahalle_id"]): i for i in self.incidents}
        scored: List[Dict[str, Any]] = []
        explanations: List[Dict[str, Any]] = []
        for idx, row in active_eval.iterrows():
            rank = idx + 1
            row_copy = row.copy()
            row_copy["topsis_sirasi"] = rank
            exp = explain_neighborhood(
                row_copy,
                evaluated_all,
                model_bundle=self.model_bundle,
                top_k_rank=max(1, min(3, len(active_eval))),
            )
            exp["hedef_no"] = rank
            exp["node_id"] = int(row["node_id"])
            rec = row_copy.to_dict()
            rec["hedef_no"] = rank
            rec["node_id"] = int(row["node_id"])
            orig = inc_by_id.get(int(row["mahalle_id"]), {})
            req_roles = list(
                orig.get("required_roles")
                or orig.get("gerekli_ekipler")
                or ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"]
            )
            done_roles = list(orig.get("completed_roles") or [])
            rec["gerekli_ekipler"] = req_roles
            rec["required_roles"] = req_roles
            rec["completed_roles"] = done_roles
            scored.append(rec)
            explanations.append(exp)

        self.scored_incidents = scored
        self.incident_explanations = explanations
        valid_ids = {int(r["mahalle_id"]) for r in scored}
        if self.selected_incident_id not in valid_ids:
            self.selected_incident_id = int(scored[0]["mahalle_id"])

        self._refresh_incident_panel()
        self._refresh_advisor_view()

    def _get_active_team_assignment(self) -> Optional[Dict[str, Any]]:
        """Üst barda seçili olan ekibin aktif görevlendirmesini döndürür."""
        return next((a for a in self.assignments if a["team"] == self.active_team), None)

    def _get_selected_incident_record(self) -> Optional[Dict[str, Any]]:
        if not self.scored_incidents:
            return None
        if self.selected_incident_id is not None:
            found = next(
                (r for r in self.scored_incidents if int(r["mahalle_id"]) == int(self.selected_incident_id)),
                None,
            )
            if found is not None:
                return found
        return self.scored_incidents[0]

    def _update_complete_button(self) -> None:
        sel_rec = self._get_selected_incident_record()
        role_labels = {
            "Arama-Kurtarma": "AK",
            "Sağlık (UMKE)": "UMKE",
            "İtfaiye / Ağır Araç": "İTF",
        }
        if sel_rec is None:
            self.role_done_title.configure(
                text="Görev Tamamlama (Aktif Hedef Yok)",
                text_color=TEXT_MUTED,
            )
            for r_key, btn in self.role_complete_btns.items():
                btn.configure(
                    text=f"✓ {role_labels[r_key]} Bitti",
                    state="disabled",
                    fg_color="#1E293B",
                    text_color="#64748B",
                )
            return

        hno = int(sel_rec["hedef_no"])
        req_roles = list(
            sel_rec.get("required_roles")
            or sel_rec.get("gerekli_ekipler")
            or ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"]
        )
        done_roles = set(sel_rec.get("completed_roles") or [])
        self.role_done_title.configure(
            text=f"H{hno} — Ekip Bazlı Görev Tamamla",
            text_color=CYAN_ACCENT,
        )
        for r_key, btn in self.role_complete_btns.items():
            short = role_labels[r_key]
            if r_key in done_roles:
                btn.configure(
                    text=f"✓ {short} Tamam",
                    state="disabled",
                    fg_color="#14532D",
                    text_color="#86EFAC",
                )
            elif r_key in req_roles:
                btn.configure(
                    text=f"✓ {short} Bitti",
                    state="disabled" if self._is_readonly() else "normal",
                    fg_color=NEON_GREEN_DARK,
                    hover_color="#166534",
                    text_color="#FFFFFF",
                )
            else:
                btn.configure(
                    text=f"— {short}",
                    state="disabled",
                    fg_color="#1E293B",
                    text_color="#64748B",
                )

    def _refresh_incident_panel(self) -> None:
        for widget in self.incident_list_box.winfo_children():
            widget.destroy()

        if not self.scored_incidents:
            ctk.CTkLabel(
                self.incident_list_box,
                text="Henüz aktif enkaz ihbarı yok.\n'+ İhbar Ekle' ile hedef ekleyin.",
                justify="left",
                wraplength=300,
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color=TEXT_MUTED,
            ).pack(anchor="w", padx=10, pady=10)
            self._update_complete_button()
            return

        asgns_by_hedef: Dict[int, List[Dict[str, Any]]] = {}
        for a in self.assignments:
            asgns_by_hedef.setdefault(int(a["hedef_no"]), []).append(a)

        for rec in self.scored_incidents:
            inc_id = int(rec["mahalle_id"])
            hedef_no = int(rec["hedef_no"])
            cls = str(rec["ml_tahmin_sinifi"])
            color = CLASS_COLORS.get(cls, CYAN_ACCENT)
            is_selected = inc_id == self.selected_incident_id
            hedef_asgns = asgns_by_hedef.get(hedef_no, [])

            row = ctk.CTkFrame(
                self.incident_list_box,
                fg_color="#24344D" if is_selected else CARD_BG,
                corner_radius=6,
                border_width=2 if is_selected else 1,
                border_color=CYAN_ACCENT if is_selected else (color if hedef_no == 1 else BORDER_COLOR),
            )
            row.pack(fill="x", padx=5, pady=3)

            badge = ctk.CTkLabel(
                row,
                text=f"H{hedef_no}",
                fg_color=color,
                text_color="#0F172A" if cls == "Orta" else "#FFFFFF",
                corner_radius=5,
                font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
                width=26,
            )
            badge.pack(side="left", padx=(6, 4), pady=5)

            info_txt = _truncate(str(rec["mahalle_adi"]), 14 if len(hedef_asgns) > 1 else 18)
            lbl = ctk.CTkLabel(
                row,
                text=info_txt,
                font=ctk.CTkFont(
                    family="Segoe UI",
                    size=11,
                    weight="bold" if hedef_no == 1 else "normal",
                ),
                text_color=TEXT_PRIMARY,
                anchor="w",
            )
            lbl.pack(side="left", fill="x", expand=True, padx=(0, 4))

            click_widgets = [row, badge, lbl]
            req_types = rec.get("gerekli_ekipler")
            if not isinstance(req_types, list) or not req_types:
                req_types = ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"]
            assigned_types = {a.get("team_type") for a in hedef_asgns}
            missing_types = [t for t in req_types if t not in assigned_types]

            if missing_types:
                miss_txt = (
                    "Beklemede"
                    if not hedef_asgns
                    else "Beklemede"
                )
                miss_tag = ctk.CTkLabel(
                    row,
                    text=miss_txt,
                    fg_color="#334155",
                    text_color=TEXT_MUTED,
                    corner_radius=5,
                    font=ctk.CTkFont(family="Segoe UI", size=9, weight="bold"),
                    width=54,
                )
                miss_tag.pack(side="right", padx=(2, 5), pady=5)
                click_widgets.append(miss_tag)

            for asgn in hedef_asgns:
                short_team = (
                    str(asgn["team"])
                    .replace("AFAD-", "")
                    .replace("İTFAİYE", "İTF")
                )
                team_tag = ctk.CTkLabel(
                    row,
                    text=short_team,
                    fg_color=asgn["team_color"],
                    text_color="#FFFFFF",
                    corner_radius=5,
                    font=ctk.CTkFont(family="Consolas", size=9, weight="bold"),
                    width=44,
                )
                team_tag.pack(side="right", padx=(2, 3), pady=5)
                click_widgets.append(team_tag)

            for w in click_widgets:
                w.bind("<Button-1>", lambda _e, mid=inc_id: self._select_incident(mid))

        self._update_complete_button()

    def _select_incident(self, mahalle_id: int) -> None:
        self.selected_incident_id = mahalle_id
        self._refresh_incident_panel()

    def _edit_selected_incident(self) -> None:
        if self.selected_incident_id is None:
            return
        target_inc = next(
            (i for i in self.incidents if int(i["mahalle_id"]) == self.selected_incident_id),
            None,
        )
        if target_inc is None:
            return

        dlg = IncidentDialog(self, default_name=target_inc["mahalle_adi"], initial_data=target_inc)
        self.wait_window(dlg)
        if dlg.result is None:
            return

        target_inc.update(dlg.result)
        req_roles = list(
            target_inc.get("gerekli_ekipler")
            or ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"]
        )
        target_inc["required_roles"] = req_roles
        target_inc["completed_roles"] = [
            r for r in (target_inc.get("completed_roles") or []) if r in req_roles
        ]
        self.old_primary_route = None
        self._rescore_active_incidents()
        self._log(f"İhbar güncellendi: {target_inc['mahalle_adi']} ({target_inc['hasar_durumu_lbl']}).")
        self._recalculate_routes(keep_old=False)

    def _delete_selected_incident(self) -> None:
        if self.selected_incident_id is None:
            return
        target_inc = next(
            (i for i in self.incidents if int(i["mahalle_id"]) == self.selected_incident_id),
            None,
        )
        if target_inc is None:
            return

        self.incidents = [
            i for i in self.incidents if int(i["mahalle_id"]) != self.selected_incident_id
        ]
        self.old_primary_route = None
        self._rescore_active_incidents()
        self._log(f"İhbar silindi: {target_inc['mahalle_adi']}.")
        self._recalculate_routes(keep_old=False)

    def _complete_role_for_selected_target(self, role_name: str) -> None:
        sel_rec = self._get_selected_incident_record()
        if sel_rec is None:
            self._log("Tamamlanacak aktif hedef bulunmuyor.")
            return
        self._complete_role_for_target(int(sel_rec["mahalle_id"]), role_name)

    def _complete_team_role(self, team_code: str) -> None:
        """LAN (/ekip) veya ekip bazlı tamamlama: yalnızca bu ekibin uzmanlığını tamamlar."""
        asgn = next((a for a in self.assignments if a["team"] == team_code), None)
        if asgn is not None:
            role_name = self.team_types.get(team_code, DEFAULT_TEAM_TYPE)
            self._complete_role_for_target(
                int(asgn["target_id"]), role_name, completing_team=team_code
            )
            return

        sup = next((s for s in self.support_assignments if s["team"] == team_code), None)
        if sup is not None:
            self.teams[team_code] = int(sup["target_node"])
            self.team_statuses[team_code] = "Müsait"
            self._support_priority_teams.add(team_code)
            self._log(
                f"✓ {team_code} destek görevini tamamladı ({sup.get('support_label', '')}) ve Müsait oldu."
            )
            self._recalculate_routes(keep_old=False)
            return

        self._log(f"{team_code} için atanmış aktif görev bulunmuyor.")

    def _complete_role_for_target(
        self,
        target_id: int,
        role_name: str,
        completing_team: Optional[str] = None,
    ) -> None:
        """
        Hedefi hemen silmeden yalnızca ilgili uzmanlığın görevini tamamlar.
        İşini bitiren ekip hedefe taşınıp Müsait olur ve yeni göreve (önce Destek Gerekli) yönlenir.
        İstenen tüm uzmanlıklar tamamlandığında hedef haritadan ve listeden kaldırılır.
        """
        inc = next(
            (i for i in self.incidents if int(i["mahalle_id"]) == int(target_id)), None
        )
        if inc is None:
            return
        rec = next(
            (r for r in self.scored_incidents if int(r["mahalle_id"]) == int(target_id)),
            None,
        )
        hedef_no = int(rec["hedef_no"]) if rec is not None else 1
        target_name = str(inc["mahalle_adi"])
        target_node = int(inc["node_id"])

        req_roles = list(
            inc.get("required_roles")
            or inc.get("gerekli_ekipler")
            or ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"]
        )
        done_roles = list(inc.get("completed_roles") or [])
        if role_name not in done_roles:
            done_roles.append(role_name)
        inc["required_roles"] = req_roles
        inc["completed_roles"] = done_roles

        # Bu hedefte bu uzmanlık için çalışan ekibi/ekipleri hedefe taşı ve Müsait yap
        freed_teams = [
            str(a["team"])
            for a in self.assignments
            if int(a["target_id"]) == int(target_id) and a.get("team_type") == role_name
        ]
        if completing_team and completing_team not in freed_teams:
            freed_teams.append(completing_team)

        for tcode in freed_teams:
            self.teams[tcode] = target_node
            self.team_statuses[tcode] = "Müsait"
            self._support_priority_teams.add(tcode)

        all_done = all(r in done_roles for r in req_roles)
        role_short_map = {
            "Arama-Kurtarma": "AFAD-AK",
            "Sağlık (UMKE)": "UMKE",
            "İtfaiye / Ağır Araç": "İTFAİYE",
        }
        r_short = role_short_map.get(role_name, role_name)
        teams_txt = ", ".join(freed_teams) if freed_teams else r_short

        if all_done:
            self.completed_incidents.append(
                {
                    "mahalle_adi": target_name,
                    "team": teams_txt,
                    "ml_tahmin_sinifi": rec["ml_tahmin_sinifi"] if rec else "—",
                    "topsis_skoru": rec["topsis_skoru"] if rec else 0.0,
                    "completed_at": datetime.now().strftime("%H:%M:%S"),
                }
            )
            self.incidents = [
                i for i in self.incidents if int(i["mahalle_id"]) != int(target_id)
            ]
            self._log(
                f"✓ H{hedef_no} ({target_name}) — Hedef tüm ekiplerce tamamlandı! "
                f"({teams_txt} Müsait)"
            )
        else:
            remaining = [
                role_short_map.get(r, r) for r in req_roles if r not in done_roles
            ]
            self._log(
                f"✓ H{hedef_no} ({target_name}): {teams_txt} görevini tamamladı "
                f"(devam eden: {', '.join(remaining)})."
            )

        self.old_primary_route = None
        self._rescore_active_incidents()
        self._recalculate_routes(keep_old=False)

    def _complete_top_target(self) -> None:
        """Geriye dönük uyumluluk için aktif ekibin uzmanlığını tamamlar."""
        self._complete_team_role(self.active_team)

    def _extract_route_streets(self, nodes: List[int]) -> str:
        """Hesaplanan rota düğümleri boyunca geçilen cadde isimlerini sıralı özetler."""
        if self.graph is None or len(nodes) < 2:
            return "Ana yol güzergâhı"
        streets: List[str] = []
        for u, v in zip(nodes[:-1], nodes[1:]):
            edge_dict = self.graph.get_edge_data(int(u), int(v))
            if not edge_dict:
                continue
            chosen_name = ""
            best_len = float("inf")
            for attrs in edge_dict.values():
                raw_name = attrs.get("name")
                if isinstance(raw_name, list):
                    raw_name = next((str(x).strip() for x in raw_name if str(x).strip()), "")
                elif raw_name is not None:
                    raw_name = str(raw_name).strip()
                else:
                    raw_name = ""
                elen = float(attrs.get("length", 1e9))
                if raw_name and elen < best_len:
                    best_len = elen
                    chosen_name = raw_name
            if chosen_name and (not streets or streets[-1] != chosen_name):
                streets.append(chosen_name)
        if not streets:
            return "Ana yol güzergâhı"
        if len(streets) > 6:
            return " → ".join(streets[:3] + ["..."] + streets[-2:])
        return " → ".join(streets)

    def _recalculate_routes(self, keep_old: bool = False) -> None:
        """
        Ortak Uzmanlık + Öncelikli Destek Görevlendirmesi:
        1) Herhangi bir hedefte 'Destek Gerekli' durumunda ekip varsa, yeni boşa çıkan
           (Müsait yapılan veya görevini tamamlayan) ekipler normal hedeflerden ÖNCE
           doğrudan o Destek Gerekli hedefine yönlendirilir.
        2) Kalan ekipler uzmanlık tiplerine göre (AFAD-AK, UMKE, İTFAİYE) H1, H2...
           hedeflerine eş zamanlı sevk edilir.
        """
        if self.graph is None:
            return

        placed_teams = {
            code: nid for code, nid in self.teams.items() if nid is not None
        }
        if not placed_teams:
            self.assignments = []
            self.support_assignments = []
            self.primary_assignment = None
            self.primary_route = None
            self.continuation_routes = []
            self.unreachable_teams = set()
            self.has_unreachable_route = False
            self._refresh_incident_panel()
            self._update_kpis()
            self._update_route_comparison()
            self._redraw_map()
            self._refresh_lan_snapshot()
            if self.advisor_view_mode == "Aktif Enkaz İhbarları":
                self._refresh_advisor_view()
            return

        if keep_old and self.primary_route is not None and self.old_primary_route is None:
            self.old_primary_route = self.primary_route

        t0 = time.perf_counter()
        prev_asgn_by_team = {a["team"]: a for a in self.assignments}
        prev_support_helpers = {s["team"] for s in self.support_assignments}
        active_incident_by_id = {int(r["mahalle_id"]): r for r in self.scored_incidents}

        needing_support = [
            code
            for code in placed_teams
            if self.team_statuses.get(code) == "Destek Gerekli"
        ]

        # 0) Destek Gerekli ekiplerin kendi hedef konumlarını belirle
        need_dest_info: Dict[str, Tuple[int, str, Optional[int]]] = {}
        for need_code in needing_support:
            prev_a = prev_asgn_by_team.get(need_code)
            if prev_a is not None and int(prev_a["target_id"]) in active_incident_by_id:
                rec = active_incident_by_id[int(prev_a["target_id"])]
                need_dest_info[need_code] = (
                    int(rec["node_id"]),
                    f"H{int(rec['hedef_no'])} ({need_code} DESTEK)",
                    int(rec["hedef_no"]),
                )
            elif self.scored_incidents:
                # Önceki hedefi yoksa uzmanlığına uyan en öncelikli hedefi al
                nttype = self.team_types.get(need_code, DEFAULT_TEAM_TYPE)
                matched = next(
                    (
                        r
                        for r in self.scored_incidents
                        if nttype
                        in (
                            r.get("gerekli_ekipler")
                            or ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"]
                        )
                    ),
                    self.scored_incidents[0],
                )
                need_dest_info[need_code] = (
                    int(matched["node_id"]),
                    f"H{int(matched['hedef_no'])} ({need_code} DESTEK)",
                    int(matched["hedef_no"]),
                )
            else:
                need_dest_info[need_code] = (
                    int(placed_teams[need_code]),
                    f"{need_code} DESTEK",
                    None,
                )

        # 1) ÖNCELİKLİ DESTEK SEVKİ: Yeni Müsait olan / görevini bitiren veya zaten destek
        # görevinde bulunan ekipler normal hedeflerden ÖNCE Destek Gerekli hedefine atanır.
        support_assignments: List[Dict[str, Any]] = []
        support_assigned_teams = set()
        unreachable_teams = set()
        if needing_support:
            priority_helpers = {
                c: int(nid)
                for c, nid in placed_teams.items()
                if c not in needing_support
                and (
                    c in self._support_priority_teams
                    or c in prev_support_helpers
                    or self.team_statuses.get(c) == "Müsait"
                )
            }
            for need_code in needing_support:
                if not priority_helpers:
                    break
                dest_nid, dest_label, dest_hedef_no = need_dest_info[need_code]
                best_helper: Optional[str] = None
                best_sup_route: Optional[Dict[str, Any]] = None
                had_no_path = False
                for h_code, h_nid in priority_helpers.items():
                    if int(h_nid) == int(dest_nid):
                        continue
                    try:
                        cand = compute_route(
                            self.graph,
                            source=int(h_nid),
                            target=dest_nid,
                            algorithm=self.algorithm,
                            closed_edges=self.closed_edges,
                            prefer_main_roads=self.prefer_main_roads,
                        )
                        if (
                            best_sup_route is None
                            or cand["total_length_m"] < best_sup_route["total_length_m"]
                        ):
                            best_helper = h_code
                            best_sup_route = cand
                    except nx.NetworkXNoPath:
                        had_no_path = True
                        continue
                if best_helper is not None and best_sup_route is not None:
                    support_assignments.append(
                        {
                            "team": best_helper,
                            "team_color": self._team_color(best_helper),
                            "support_target_team": need_code,
                            "support_label": dest_label,
                            "hedef_no": dest_hedef_no,
                            "target_node": dest_nid,
                            "route": best_sup_route,
                            "street_summary": self._extract_route_streets(best_sup_route["nodes"]),
                        }
                    )
                    support_assigned_teams.add(best_helper)
                    self._support_priority_teams.discard(best_helper)
                    del priority_helpers[best_helper]
                elif had_no_path:
                    unreachable_teams.update(priority_helpers.keys())
        else:
            self._support_priority_teams.clear()

        # 2) NORMAL UZMANLIK GÖREVLENDİRMESİ (destek görevine alınanlar hariç)
        assignments: List[Dict[str, Any]] = []
        assigned_teams_set = set(support_assigned_teams)
        covered_hedefs = set()

        teams_by_type: Dict[str, Dict[str, int]] = {}
        for code, nid in placed_teams.items():
            if code in support_assigned_teams:
                continue
            ttype = self.team_types.get(code, DEFAULT_TEAM_TYPE)
            teams_by_type.setdefault(ttype, {})[code] = int(nid)

        for ttype, type_pool in teams_by_type.items():
            available_in_type = dict(type_pool)
            is_heavy = ttype == "İtfaiye / Ağır Araç"
            matching_recs = []
            for rec in self.scored_incidents:
                req_types = rec.get("required_roles") or rec.get("gerekli_ekipler")
                if not isinstance(req_types, list) or not req_types:
                    req_types = ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"]
                done_roles = set(rec.get("completed_roles") or [])
                if ttype in req_types and ttype not in done_roles:
                    matching_recs.append(rec)

            for rec in matching_recs:
                if not available_in_type:
                    break
                target_id = int(rec["mahalle_id"])
                target_node = int(rec["node_id"])
                # Manuel Müsait yapılan ekibi başka boş hedef varsa eski hedefine geri bağlama
                cand_codes = list(available_in_type.keys())
                if len(matching_recs) > 1:
                    non_released = [
                        c for c in cand_codes
                        if self._manual_released_targets.get(c) != target_id
                    ]
                    if non_released:
                        cand_codes = non_released

                best_team: Optional[str] = None
                best_route: Optional[Dict[str, Any]] = None
                had_no_path = False
                for code in cand_codes:
                    team_nid = available_in_type[code]
                    try:
                        cand_route = compute_route(
                            self.graph,
                            source=int(team_nid),
                            target=target_node,
                            algorithm=self.algorithm,
                            closed_edges=self.closed_edges,
                            prefer_main_roads=(self.prefer_main_roads or is_heavy),
                        )
                        if (
                            best_route is None
                            or cand_route["total_length_m"] < best_route["total_length_m"]
                        ):
                            best_team = code
                            best_route = cand_route
                    except nx.NetworkXNoPath:
                        had_no_path = True
                        continue

                if best_team is not None and best_route is not None:
                    assignments.append(
                        {
                            "team": best_team,
                            "team_type": ttype,
                            "team_color": self._team_color(best_team),
                            "hedef_no": int(rec["hedef_no"]),
                            "target_id": target_id,
                            "target_name": str(rec["mahalle_adi"]),
                            "target_node": target_node,
                            "route": best_route,
                            "street_summary": self._extract_route_streets(best_route["nodes"]),
                        }
                    )
                    assigned_teams_set.add(best_team)
                    covered_hedefs.add(int(rec["hedef_no"]))
                    del available_in_type[best_team]
                elif had_no_path:
                    unreachable_teams.update(cand_codes)

        self._manual_released_targets.clear()

        # Öncelik sırasına göre sırala (H1 önce, ardından H2...)
        assignments.sort(key=lambda a: (a["hedef_no"], a["team"]))
        available = {
            c: n for c, n in placed_teams.items() if c not in assigned_teams_set
        }
        unassigned_targets = [
            rec for rec in self.scored_incidents if int(rec["hedef_no"]) not in covered_hedefs
        ]

        # 3) Hâlâ boşta kalan ekip varsa ve destek bekleyen ekip varsa ek destek olarak yönlendir
        asgn_by_team = {a["team"]: a for a in assignments}
        already_helped = {s["support_target_team"] for s in support_assignments}
        for need_code in needing_support:
            if need_code in already_helped:
                continue
            helper_candidates = {
                c: n for c, n in available.items() if c != need_code
            }
            if not helper_candidates:
                break

            need_asgn = asgn_by_team.get(need_code)
            if need_asgn is not None:
                dest_nid = int(need_asgn["target_node"])
                dest_label = f"H{need_asgn['hedef_no']} ({need_code} DESTEK)"
                dest_hedef_no: Optional[int] = int(need_asgn["hedef_no"])
            else:
                dest_nid, dest_label, dest_hedef_no = need_dest_info[need_code]

            best_helper = None
            best_sup_route = None
            had_no_path = False
            for h_code, h_nid in helper_candidates.items():
                if int(h_nid) == int(dest_nid):
                    continue
                try:
                    cand = compute_route(
                        self.graph,
                        source=int(h_nid),
                        target=dest_nid,
                        algorithm=self.algorithm,
                        closed_edges=self.closed_edges,
                        prefer_main_roads=self.prefer_main_roads,
                    )
                    if (
                        best_sup_route is None
                        or cand["total_length_m"] < best_sup_route["total_length_m"]
                    ):
                        best_helper = h_code
                        best_sup_route = cand
                except nx.NetworkXNoPath:
                    had_no_path = True
                    continue
            if best_helper is not None and best_sup_route is not None:
                support_assignments.append(
                    {
                        "team": best_helper,
                        "team_color": self._team_color(best_helper),
                        "support_target_team": need_code,
                        "support_label": dest_label,
                        "hedef_no": dest_hedef_no,
                        "target_node": dest_nid,
                        "route": best_sup_route,
                        "street_summary": self._extract_route_streets(best_sup_route["nodes"]),
                    }
                )
                del available[best_helper]
            elif had_no_path:
                unreachable_teams.update(helper_candidates.keys())

        # Başka bir hedefe/desteğe başarıyla atanan ekipleri unreachable kümesinden çıkar
        busy_teams = {a["team"] for a in assignments} | {
            s["team"] for s in support_assignments
        }
        unreachable_teams -= busy_teams

        self.last_route_ms = (time.perf_counter() - t0) * 1000.0
        self.assignments = assignments
        self.support_assignments = support_assignments
        self.unreachable_teams = unreachable_teams
        self.has_unreachable_route = bool(unreachable_teams) or (
            bool(placed_teams)
            and bool(self.scored_incidents)
            and not assignments
            and not support_assignments
        )
        for code in self.teams:
            cur_st = self.team_statuses.get(code, "Müsait")
            if code in busy_teams and cur_st == "Müsait":
                self.team_statuses[code] = "Yolda"
            elif code not in busy_teams and cur_st == "Yolda":
                self.team_statuses[code] = "Müsait"
        self._sync_team_status_menu()

        self.primary_assignment = next(
            (a for a in assignments if a["hedef_no"] == 1), None
        )
        self.primary_route = (
            self.primary_assignment["route"] if self.primary_assignment is not None else None
        )

        if self.primary_assignment is not None:
            r = self.primary_assignment["route"]
            self._log(
                f"[{self.algorithm.upper()}] {self.primary_assignment['team']} → HEDEF 1 "
                f"({self.primary_assignment['target_name']}): "
                f"{r['total_length_m']:.0f} m ({_format_eta(r['total_length_m'])})."
            )
            for sec in assignments:
                if sec["hedef_no"] > 1:
                    sr = sec["route"]
                    self._log(
                        f"  ↳ {sec['team']} → HEDEF {sec['hedef_no']} "
                        f"({sec['target_name']}): {sr['total_length_m']:.0f} m ({_format_eta(sr['total_length_m'])})."
                    )
        elif self.scored_incidents:
            self._log(
                "⚠ Ulaşılabilir rota yok — alternatif ekip veya yol açılması gerekli!"
            )

        for sup in support_assignments:
            sr = sup["route"]
            self._log(
                f"🆘 DESTEK YÖNLENDİRME: {sup['team']} → {sup.get('support_label', sup['support_target_team'] + ' DESTEK')} "
                f"({sr['total_length_m']:.0f} m, {_format_eta(sr['total_length_m'])})."
            )

        # Ekipten fazla hedef varsa kalan hedefler için kesikli devam rotası çiz
        self.continuation_routes = []
        if unassigned_targets and assignments:
            prev_node = int(assignments[-1]["target_node"])
            for rec in unassigned_targets:
                next_node = int(rec["node_id"])
                try:
                    seg_route = compute_route(
                        self.graph,
                        source=prev_node,
                        target=next_node,
                        algorithm=self.algorithm,
                        closed_edges=self.closed_edges,
                        prefer_main_roads=self.prefer_main_roads,
                    )
                    self.continuation_routes.append(seg_route)
                    prev_node = next_node
                except nx.NetworkXNoPath:
                    continue

        self._refresh_incident_panel()
        self._update_kpis()
        self._update_route_comparison()
        self._redraw_map()
        self._refresh_lan_snapshot()
        if self.advisor_view_mode == "Aktif Enkaz İhbarları":
            self._refresh_advisor_view()

    def _update_route_comparison(self) -> None:
        placed_count = sum(1 for nid in self.teams.values() if nid is not None)
        if placed_count == 0 and not self.scored_incidents:
            self.route_comp_lbl.configure(
                text="1) Ekip Seç ile başlangıç belirleyin\n2) + İhbar Ekle ile hedef ekleyin."
            )
            return
        if placed_count == 0:
            self.route_comp_lbl.configure(
                text=f"{len(self.scored_incidents)} ihbar sıralandı.\nRota için 'Ekip Seç' ile ekip konumlandırın."
            )
            return
        if not self.scored_incidents and not self.support_assignments:
            placed_names = ", ".join(k for k, v in self.teams.items() if v is not None)
            self.route_comp_lbl.configure(
                text=f"Hazır ekip(ler): {placed_names}\n'+ İhbar Ekle' veya '⚡ Tatbikat / Simülasyon' kullanın."
            )
            return

        algo_label = "A*" if self.algorithm == "astar" else "Dijkstra"
        road_mode = "Ağır Araç" if self.prefer_main_roads else "En Kısa"
        ms = self.last_route_ms or 0.0

        if not self.assignments and not self.support_assignments:
            self.route_comp_lbl.configure(
                text=(
                    f"Mod: {algo_label} / {road_mode} ({ms:.2f} ms)\n"
                    f"⚠ Ulaşılabilir rota yok — alternatif ekip veya yol açılması gerekli"
                ),
                text_color=RED_ALERT,
            )
            return

        lines = [f"Mod: {algo_label} / {road_mode} ({ms:.2f} ms)"]
        for asgn in self.assignments:
            dist_m = asgn["route"]["total_length_m"]
            eta = _format_eta(dist_m)
            prefix = f"{asgn['team']} → H{asgn['hedef_no']}"
            if asgn["hedef_no"] == 1 and self.old_primary_route is not None:
                old_m = self.old_primary_route["total_length_m"]
                diff = dist_m - old_m
                sign = "+" if diff >= 0 else ""
                lines.append(f"{prefix}: {dist_m:.0f}m ({eta}) [{sign}{diff:.0f}m]")
            else:
                lines.append(f"{prefix}: {dist_m:.0f}m ({eta})")

        for sup in self.support_assignments:
            dist_m = sup["route"]["total_length_m"]
            eta = _format_eta(dist_m)
            lines.append(
                f"{sup['team']} → {sup.get('support_label', sup['support_target_team'] + ' DESTEK')}: {dist_m:.0f}m ({eta})"
            )

        if self.continuation_routes:
            cont_m = sum(r["total_length_m"] for r in self.continuation_routes)
            lines.append(f"Devam ({len(self.continuation_routes)}): +{cont_m:.0f}m ({_format_eta(cont_m)})")

        if self.has_unreachable_route:
            lines.append("⚠ Ulaşılabilir rota yok — alternatif ekip veya yol açılması gerekli")
            self.route_comp_lbl.configure(text="\n".join(lines), text_color=AMBER_WARN)
        else:
            self.route_comp_lbl.configure(text="\n".join(lines), text_color=TEXT_PRIMARY)

    # ------------------------------------------------------------------
    # Rapor Kaydet (data/exports/durum_raporu_YYYYMMDD_HHMM.txt)
    # ------------------------------------------------------------------
    def _export_status_report(self) -> Path:
        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        filename = f"durum_raporu_{now.strftime('%Y%m%d_%H%M')}.txt"
        out_path = EXPORTS_DIR / filename

        lines = [
            "================================================================",
            "AFETNET-Lite — ÇEVRİMDIŞI SAHA DURUM RAPORU",
            "================================================================",
            f"Tarih / Saat     : {now.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Bölge Paketi     : {REGION_KEY_TO_DISPLAY[self.current_region]} ({self.current_region})",
            f"Ekip Kodu        : {self._team_code()}",
            f"Rota Ayarı       : {self.algorithm.upper()} | Ana Cadde Önceliği: {'AÇIK' if self.prefer_main_roads else 'KAPALI'}",
            f"Kapalı Yol Sayısı: {len(self.closed_edges)}",
            "",
            "--- AKTİF ENKAZ İHBARLARI (TOPSIS + RANDOM FOREST) ---",
        ]

        if self.scored_incidents:
            for rec in self.scored_incidents:
                lines.append(
                    f"  HEDEF {rec['hedef_no']}: {rec['mahalle_adi']} | "
                    f"ML: {rec['ml_tahmin_sinifi']} (%{float(rec['ml_guven']) * 100:.0f}) | "
                    f"TOPSIS: {float(rec['topsis_skoru']):.3f} | "
                    f"Hasar: {rec.get('hasar_durumu_lbl', rec['hasar_ihbari'])}, "
                    f"Mahsur: {rec.get('mahsur_kisi_lbl', rec['nufus'])}, "
                    f"Ulaşım: {rec.get('ulasim_durumu_lbl', rec['erisilebilirlik'])}"
                )
        else:
            lines.append("  Aktif enkaz ihbarı bulunmamaktadır.")

        lines.append("")
        lines.append("--- TAMAMLANAN İHBARLAR ---")
        if self.completed_incidents:
            for item in self.completed_incidents:
                lines.append(
                    f"  [✓ {item['completed_at']}] {item['mahalle_adi']} "
                    f"(ML: {item['ml_tahmin_sinifi']}, TOPSIS: {float(item['topsis_skoru']):.3f})"
                )
        else:
            lines.append("  Henüz tamamlanan ihbar yok.")

        lines.append("")
        lines.append("--- AKTİF EKİP GÖREVLENDİRMELERİ ---")
        if self.assignments:
            for asgn in self.assignments:
                r = asgn["route"]
                lines.append(
                    f"  {asgn['team']} -> HEDEF {asgn['hedef_no']} ({asgn['target_name']}): "
                    f"{r['total_length_m']:.0f} m (ETA @25 km/sa: {_format_eta(r['total_length_m'])})"
                )
        else:
            lines.append("  Aktif görevlendirme yok.")

        lines.append("")
        lines.append("--- KAPALI YOLLAR (KENAR ID) ---")
        if self.closed_edges:
            for u, v, k in self.closed_edges:
                lines.append(f"  {u} -> {v} (key={k})")
        else:
            lines.append("  Kapalı yol kaydı yok.")

        out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self._log(f"📄 Durum raporu kaydedildi: {out_path}")
        if not self._headless_smoke:
            messagebox.showinfo(
                "Rapor Kaydedildi",
                f"Durum raporu kaydedildi:\n{out_path}",
            )
        return out_path

    # ------------------------------------------------------------------
    # Harita Çizimi, Sıfır Boşluklu Görünüm, Zoom (+/- / ↺) ve Pan
    # ------------------------------------------------------------------
    def _geo_aspect(self, ylim: Tuple[float, float]) -> float:
        """Coğrafi enlem düzeltmeli sabit en-boy oranı (yazıları ve haritayı uzatmaz)."""
        center_lat = (ylim[0] + ylim[1]) * 0.5
        return 1.0 / max(0.2, math.cos(math.radians(center_lat)))

    def _fit_limits_to_canvas(
        self, xlim: Tuple[float, float], ylim: Tuple[float, float]
    ) -> Tuple[Tuple[float, float], Tuple[float, float]]:
        """Haritanın kenarlarında boşluk kalmaması için sınırları kanvas oranına göre kırpar."""
        w_px = max(1, self.map_canvas.get_tk_widget().winfo_width())
        h_px = max(1, self.map_canvas.get_tk_widget().winfo_height())
        if w_px < 50 or h_px < 50:
            return xlim, ylim

        cx = (xlim[0] + xlim[1]) * 0.5
        cy = (ylim[0] + ylim[1]) * 0.5
        cos_lat = max(0.2, math.cos(math.radians(cy)))

        data_w = (xlim[1] - xlim[0]) * cos_lat
        data_h = ylim[1] - ylim[0]
        if data_w <= 0 or data_h <= 0:
            return xlim, ylim

        canvas_ratio = w_px / h_px
        data_ratio = data_w / data_h

        # Sabit coğrafi oran korunarak fazla eksen kırpılır -> 0 boşluk, 0 bozulma
        if canvas_ratio > data_ratio:
            new_h = data_w / canvas_ratio
            return xlim, (cy - new_h * 0.5, cy + new_h * 0.5)
        new_w_deg = (data_h * canvas_ratio) / cos_lat
        return (cx - new_w_deg * 0.5, cx + new_w_deg * 0.5), ylim

    def _on_canvas_resize(self, event: Any) -> None:
        if self.graph is None:
            return
        w_px = getattr(event, "width", 0)
        h_px = getattr(event, "height", 0)
        if w_px >= 50 and h_px >= 50:
            dpi = float(self.map_fig.get_dpi())
            self.map_fig.set_size_inches(w_px / dpi, h_px / dpi, forward=False)
            self.map_ax.set_position([0.0, 0.0, 1.0, 1.0])
        if self.view_xlim is not None and self.view_ylim is not None:
            self.view_xlim, self.view_ylim = self._fit_limits_to_canvas(
                self.view_xlim, self.view_ylim
            )
        self._apply_limits_and_draw(immediate=False)

    def _apply_limits_and_draw(self, immediate: bool = True) -> None:
        if self.full_xlim is None or self.full_ylim is None:
            return
        if self.view_xlim is not None and self.view_ylim is not None:
            xlim, ylim = self.view_xlim, self.view_ylim
        else:
            xlim, ylim = self._fit_limits_to_canvas(self.full_xlim, self.full_ylim)
        self.map_ax.set_position([0.0, 0.0, 1.0, 1.0])
        self.map_ax.set_aspect(self._geo_aspect(ylim), adjustable="datalim")
        self.map_ax.set_xlim(xlim)
        self.map_ax.set_ylim(ylim)
        if immediate:
            self.map_canvas.draw()
        else:
            self.map_canvas.draw_idle()

    def _route_segments(self, route: Dict[str, Any]) -> List[List[Tuple[float, float]]]:
        assert self.graph is not None
        segs: List[List[Tuple[float, float]]] = []
        for u, v in zip(route["nodes"][:-1], route["nodes"][1:]):
            x1, y1 = float(self.graph.nodes[u]["x"]), float(self.graph.nodes[u]["y"])
            x2, y2 = float(self.graph.nodes[v]["x"]), float(self.graph.nodes[v]["y"])
            segs.append([(x1, y1), (x2, y2)])
        return segs

    def _closed_segments_and_midpoints(
        self,
    ) -> Tuple[List[List[Tuple[float, float]]], List[Tuple[float, float]]]:
        assert self.graph is not None
        segs: List[List[Tuple[float, float]]] = []
        mids: List[Tuple[float, float]] = []
        seen_undirected = set()

        for u, v, _ in self.closed_edges:
            if u in self.graph.nodes and v in self.graph.nodes:
                x1, y1 = float(self.graph.nodes[u]["x"]), float(self.graph.nodes[u]["y"])
                x2, y2 = float(self.graph.nodes[v]["x"]), float(self.graph.nodes[v]["y"])
                segs.append([(x1, y1), (x2, y2)])
                pair = (min(u, v), max(u, v))
                if pair not in seen_undirected:
                    seen_undirected.add(pair)
                    mids.append(((x1 + x2) * 0.5, (y1 + y2) * 0.5))
        return segs, mids

    def _redraw_map(self) -> None:
        if self.graph is None:
            return
        ax = self.map_ax
        ax.clear()
        ax.set_facecolor(BG_DARK)
        ax.set_position([0.0, 0.0, 1.0, 1.0])

        # 1) Gerçek çevrimdışı sokak haritası altlığı (sabit coğrafi oran)
        if self.basemap_img is not None and self.basemap_extent is not None:
            ax.imshow(
                self.basemap_img,
                extent=self.basemap_extent,
                zorder=0,
                interpolation="bilinear",
                alpha=0.92,
            )

        # 2) Hafif yol ağı katmanı
        if len(self.edge_segments) > 0:
            ax.add_collection(
                LineCollection(
                    self.edge_segments,
                    colors="#1E293B" if self.basemap_img is not None else ROAD_BASE,
                    linewidths=0.6 if self.basemap_img is not None else 0.9,
                    alpha=0.25 if self.basemap_img is not None else 0.85,
                    zorder=1,
                )
            )

        # 3) Seçilmiş ana cadde ve önemli nokta etiketleri
        for lbl in self.map_labels:
            kind = lbl.get("kind", "cadde")
            if kind == "hastane":
                txt_color, edge_color, prefix = "#FCA5A5", RED_ALERT, "+ "
            elif kind in {"meydan", "kurum", "mahalle"}:
                txt_color, edge_color, prefix = "#7DD3FC", "#0284C7", ""
            else:
                txt_color, edge_color, prefix = "#F1F5F9", "#475569", ""

            ax.text(
                float(lbl["lon"]),
                float(lbl["lat"]),
                f"{prefix}{lbl['name']}",
                fontsize=7.0,
                fontweight="bold" if kind != "cadde" else "normal",
                color=txt_color,
                ha="center",
                va="center",
                zorder=2,
                clip_on=True,
                bbox=dict(
                    boxstyle="round,pad=0.18",
                    facecolor="#0F172A",
                    edgecolor=edge_color,
                    linewidth=0.7,
                    alpha=0.80,
                ),
            )

        # 3b) Güvenli Toplanma Alanları (yeşil ikon + etiket)
        if self.show_safe_zones and self.safe_zones:
            sx = [float(z["lon"]) for z in self.safe_zones]
            sy = [float(z["lat"]) for z in self.safe_zones]
            ax.scatter(
                sx,
                sy,
                marker="s",
                s=115,
                c="#10B981",
                edgecolors="#FFFFFF",
                linewidths=1.4,
                zorder=3.6,
            )
            for z in self.safe_zones:
                ax.annotate(
                    z["name"],
                    (float(z["lon"]), float(z["lat"])),
                    xytext=(0, -13),
                    textcoords="offset points",
                    ha="center",
                    va="top",
                    color="#ECFDF5",
                    fontsize=6.8,
                    fontweight="bold",
                    zorder=3.8,
                    clip_on=True,
                    bbox=dict(
                        boxstyle="round,pad=0.18",
                        facecolor="#065F46",
                        edgecolor="#34D399",
                        linewidth=0.7,
                        alpha=0.90,
                    ),
                )

        # 3c) Simüle edilen Deprem Merkez Üsleri (birden fazla destekli, kırmızı eşmerkezli halkalar)
        if self.epicenters and self.full_xlim is not None:
            base_r = (self.full_xlim[1] - self.full_xlim[0]) * 0.042
            for ep in self.epicenters:
                ex, ey = float(ep["x"]), float(ep["y"])
                mw_val = float(ep["mw"])
                ep_no = int(ep["no"])
                for mult, alpha in ((1.0, 0.34), (2.0, 0.20), (3.0, 0.11)):
                    ring = Circle(
                        (ex, ey),
                        radius=base_r * mult,
                        facecolor=RED_ALERT,
                        edgecolor=RED_ALERT,
                        linewidth=1.4,
                        alpha=alpha,
                        zorder=3.9,
                    )
                    ax.add_patch(ring)
                ax.scatter(
                    [ex],
                    [ey],
                    marker="*",
                    s=210,
                    c=RED_ALERT,
                    edgecolors="#FFFFFF",
                    linewidths=1.4,
                    zorder=8.8,
                )
                ax.annotate(
                    f"Deprem #{ep_no} (Mw {mw_val:.1f})",
                    (ex, ey),
                    xytext=(0, 14),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    color="#FFFFFF",
                    fontsize=7.6,
                    fontweight="bold",
                    zorder=10.5,
                    clip_on=True,
                    bbox=dict(
                        boxstyle="round,pad=0.22",
                        facecolor="#991B1B",
                        edgecolor="#FCA5A5",
                        linewidth=0.9,
                        alpha=0.96,
                    ),
                )

        # 4) Eski ana rota (kesikli gri)
        if self.old_primary_route and len(self.old_primary_route["nodes"]) >= 2:
            old_segs = self._route_segments(self.old_primary_route)
            ax.add_collection(
                LineCollection(
                    old_segs,
                    colors="#0F172A",
                    linewidths=5.0,
                    linestyles="dashed",
                    alpha=0.45,
                    zorder=3,
                )
            )
            ax.add_collection(
                LineCollection(
                    old_segs,
                    colors="#CBD5E1",
                    linewidths=2.8,
                    linestyles="dashed",
                    alpha=0.92,
                    zorder=3.2,
                )
            )

        # 5) Devam rotası (HEDEF 1 -> HEDEF 2 -> HEDEF 3)
        for cont_route in self.continuation_routes:
            if len(cont_route["nodes"]) >= 2:
                c_segs = self._route_segments(cont_route)
                ax.add_collection(
                    LineCollection(
                        c_segs,
                        colors="#0F172A",
                        linewidths=4.4,
                        linestyles="dashed",
                        alpha=0.55,
                        zorder=4,
                    )
                )
                ax.add_collection(
                    LineCollection(
                        c_segs,
                        colors=CYAN_ACCENT,
                        linewidths=2.4,
                        linestyles="dashed",
                        alpha=0.95,
                        zorder=4.2,
                    )
                )

        # 5b-6) Tüm ekip rotaları: üstte seçili ekibin rotası daha kalın/parlak, diğerleri ince/saydam
        for asgn in self.assignments:
            r = asgn["route"]
            if len(r["nodes"]) < 2:
                continue
            segs = self._route_segments(r)
            is_focused = asgn["team"] == self.active_team
            route_color = NEON_GREEN if asgn["hedef_no"] == 1 else asgn["team_color"]
            casing_color = "#052E16" if asgn["hedef_no"] == 1 else "#0F172A"

            if is_focused:
                ax.add_collection(
                    LineCollection(segs, colors=casing_color, linewidths=8.2, alpha=0.88, zorder=5.4)
                )
                ax.add_collection(
                    LineCollection(segs, colors=route_color, linewidths=4.5, alpha=1.0, zorder=5.6)
                )
            else:
                ax.add_collection(
                    LineCollection(segs, colors=casing_color, linewidths=4.0, alpha=0.38, zorder=4.5)
                )
                ax.add_collection(
                    LineCollection(segs, colors=route_color, linewidths=2.2, alpha=0.48, zorder=4.7)
                )

        # 6b) Otomatik DESTEK rotaları (kırmızı-eflatun vurgulu çizgi)
        for sup in self.support_assignments:
            r = sup["route"]
            if len(r["nodes"]) < 2:
                continue
            segs = self._route_segments(r)
            ax.add_collection(
                LineCollection(segs, colors="#4C0519", linewidths=7.0, alpha=0.82, zorder=5.7)
            )
            ax.add_collection(
                LineCollection(
                    segs, colors="#F43F5E", linewidths=3.6, linestyles="dashed", alpha=1.0, zorder=5.8
                )
            )

        # 7) Kapalı yollar (kalın kırmızı + kırmızı X + KAPALI)
        closed_segs, closed_mids = self._closed_segments_and_midpoints()
        if closed_segs:
            ax.add_collection(
                LineCollection(closed_segs, colors="#450A0A", linewidths=9.0, alpha=0.75, zorder=6)
            )
            ax.add_collection(
                LineCollection(closed_segs, colors=RED_ALERT, linewidths=5.5, alpha=1.0, zorder=6.5)
            )
            ax.scatter(
                [pt[0] for pt in closed_mids],
                [pt[1] for pt in closed_mids],
                marker="X",
                s=175,
                c=RED_ALERT,
                edgecolors="#FFFFFF",
                linewidths=1.6,
                zorder=9,
            )
            for px, py in closed_mids:
                ax.annotate(
                    "KAPALI",
                    (px, py),
                    xytext=(0, -14),
                    textcoords="offset points",
                    ha="center",
                    va="top",
                    color="#FFFFFF",
                    fontsize=7.0,
                    fontweight="bold",
                    zorder=10,
                    clip_on=True,
                    bbox=dict(
                        boxstyle="round,pad=0.18",
                        facecolor="#DC2626",
                        edgecolor="#FFFFFF",
                        linewidth=0.7,
                        alpha=0.95,
                    ),
                )

        # 8) Tüm konumlandırılmış AFAD ekipleri
        asgn_by_team = {a["team"]: a for a in self.assignments}
        support_needed_by_hedef: Dict[int, str] = {}
        for code in self.teams:
            if self.team_statuses.get(code) == "Destek Gerekli" and code in asgn_by_team:
                support_needed_by_hedef[int(asgn_by_team[code]["hedef_no"])] = code

        for code, nid in self.teams.items():
            if nid is None or nid not in self.graph.nodes:
                continue
            tx = float(self.graph.nodes[nid]["x"])
            ty = float(self.graph.nodes[nid]["y"])
            tcol = self._team_color(code)
            is_active = code == self.active_team
            status = self.team_statuses.get(code, "Müsait")
            # Atanmış hedefi varsa DESTEK uyarısı o hedefte gösterilir; hedefi yoksa ekibin kendisinde gösterilir
            needs_support_here = (status == "Destek Gerekli") and (code not in asgn_by_team)

            if needs_support_here:
                ax.scatter(
                    [tx],
                    [ty],
                    s=340,
                    facecolors="none",
                    edgecolors=RED_ALERT,
                    linewidths=2.8,
                    zorder=9.1,
                )

            ax.scatter(
                [tx],
                [ty],
                s=150 if is_active else 125,
                c=RED_ALERT if needs_support_here else tcol,
                edgecolors="#FFFFFF",
                linewidths=2.2 if is_active else 1.6,
                zorder=9.2,
            )
            label_text = f"⚠ {code} (DESTEK!)" if needs_support_here else code
            ax.annotate(
                label_text,
                (tx, ty),
                xytext=(0, 12),
                textcoords="offset points",
                ha="center",
                va="bottom",
                color="#FFFFFF",
                fontsize=8.0 if (is_active or needs_support_here) else 7.4,
                fontweight="bold",
                zorder=11,
                clip_on=True,
                bbox=dict(
                    boxstyle="round,pad=0.22",
                    facecolor="#B91C1C" if needs_support_here else tcol,
                    edgecolor="#FCA5A5" if needs_support_here else "#FFFFFF",
                    linewidth=1.5 if needs_support_here else (1.0 if is_active else 0.7),
                    alpha=0.96,
                ),
            )

        # 9) Aktif enkaz hedefleri: HEDEF 1, HEDEF 2, HEDEF 3... (Destek Gerekli uyarısı hedef noktasında!)
        for rec in self.scored_incidents:
            nid = int(rec["node_id"])
            if nid not in self.graph.nodes:
                continue
            hx = float(self.graph.nodes[nid]["x"])
            hy = float(self.graph.nodes[nid]["y"])
            cls = str(rec["ml_tahmin_sinifi"])
            color = CLASS_COLORS.get(cls, ORANGE_HIGH)
            hedef_no = int(rec["hedef_no"])
            txt_col = "#0F172A" if cls == "Orta" else "#FFFFFF"
            req_team = support_needed_by_hedef.get(hedef_no)

            if req_team is not None:
                ax.scatter(
                    [hx],
                    [hy],
                    s=380,
                    facecolors="none",
                    edgecolors=RED_ALERT,
                    linewidths=3.0,
                    zorder=9.4,
                )

            ax.scatter(
                [hx],
                [hy],
                s=155 if hedef_no == 1 else 120,
                c=RED_ALERT if req_team is not None else color,
                edgecolors="#FFFFFF",
                linewidths=2.0,
                zorder=9.5,
            )
            badge_txt = (
                f"⚠ HEDEF {hedef_no} — DESTEK GEREKLİ ({req_team.replace('AFAD-', '')})"
                if req_team is not None
                else f"HEDEF {hedef_no} ({cls})"
            )
            ax.annotate(
                badge_txt,
                (hx, hy),
                xytext=(0, 12),
                textcoords="offset points",
                ha="center",
                va="bottom",
                color="#FFFFFF" if req_team is not None else txt_col,
                fontsize=8.0 if (hedef_no == 1 or req_team is not None) else 7.4,
                fontweight="bold",
                zorder=11,
                clip_on=True,
                bbox=dict(
                    boxstyle="round,pad=0.22",
                    facecolor="#B91C1C" if req_team is not None else color,
                    edgecolor="#FCA5A5" if req_team is not None else "#FFFFFF",
                    linewidth=1.5 if req_team is not None else 0.9,
                    alpha=0.96,
                ),
            )

        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)

        self._apply_limits_and_draw()

    def _zoom_by_factor(self, scale: float, center: Optional[Tuple[float, float]] = None) -> None:
        if self.full_xlim is None or self.full_ylim is None:
            return
        base_xlim, base_ylim = self._fit_limits_to_canvas(self.full_xlim, self.full_ylim)
        base_w = base_xlim[1] - base_xlim[0]
        base_h = base_ylim[1] - base_ylim[0]

        cur_xlim = self.map_ax.get_xlim()
        cur_ylim = self.map_ax.get_ylim()
        cx = center[0] if center else (cur_xlim[0] + cur_xlim[1]) * 0.5
        cy = center[1] if center else (cur_ylim[0] + cur_ylim[1]) * 0.5

        new_w = (cur_xlim[1] - cur_xlim[0]) * scale
        new_h = (cur_ylim[1] - cur_ylim[0]) * scale

        # Yakınlaştırırken en fazla 3x sınırı; uzaklaştırırken tam görünüm sınırı
        if scale < 1.0:
            min_w = base_w / MAX_ZOOM_FACTOR
            min_h = base_h / MAX_ZOOM_FACTOR
            if new_w < min_w or new_h < min_h:
                ratio = max(min_w / max(1e-9, new_w), min_h / max(1e-9, new_h))
                new_w *= ratio
                new_h *= ratio
        elif scale > 1.0:
            if new_w >= base_w * 0.99 or new_h >= base_h * 0.99:
                self._reset_zoom()
                return

        rel_x = (cx - cur_xlim[0]) / max(1e-9, cur_xlim[1] - cur_xlim[0])
        rel_y = (cy - cur_ylim[0]) / max(1e-9, cur_ylim[1] - cur_ylim[0])

        self.view_xlim = (cx - rel_x * new_w, cx + (1.0 - rel_x) * new_w)
        self.view_ylim = (cy - rel_y * new_h, cy + (1.0 - rel_y) * new_h)
        self.map_ax.set_position([0.0, 0.0, 1.0, 1.0])
        self.map_ax.set_aspect(self._geo_aspect(self.view_ylim), adjustable="datalim")
        self.map_ax.set_xlim(self.view_xlim)
        self.map_ax.set_ylim(self.view_ylim)
        self.map_canvas.draw()

    def _reset_zoom(self) -> None:
        self.view_xlim = None
        self.view_ylim = None
        self._apply_limits_and_draw(immediate=True)

    def _on_map_scroll(self, event: Any) -> None:
        if event.inaxes != self.map_ax or event.xdata is None or event.ydata is None:
            return
        zoom_in = (getattr(event, "button", None) == "up") or (getattr(event, "step", 0) > 0)
        self._zoom_by_factor(0.75 if zoom_in else 1.25, (float(event.xdata), float(event.ydata)))

    def _on_map_press(self, event: Any) -> None:
        if event.inaxes != self.map_ax or event.button != 1:
            return
        if event.x is None or event.y is None:
            return
        self._press_xy_px = (float(event.x), float(event.y))
        self._pan_start_xlim = self.map_ax.get_xlim()
        self._pan_start_ylim = self.map_ax.get_ylim()
        self._is_panning = False

    def _on_map_motion(self, event: Any) -> None:
        if self._press_xy_px is None or self._pan_start_xlim is None or self._pan_start_ylim is None:
            return
        if event.x is None or event.y is None:
            return

        dx_px = float(event.x) - self._press_xy_px[0]
        dy_px = float(event.y) - self._press_xy_px[1]
        if not self._is_panning and math.hypot(dx_px, dy_px) < 5.0:
            return

        self._is_panning = True
        bbox = self.map_ax.bbox
        if bbox.width <= 0 or bbox.height <= 0:
            return

        x0, x1 = self._pan_start_xlim
        y0, y1 = self._pan_start_ylim
        dx_data = -dx_px * (x1 - x0) / bbox.width
        dy_data = -dy_px * (y1 - y0) / bbox.height

        self.view_xlim = (x0 + dx_data, x1 + dx_data)
        self.view_ylim = (y0 + dy_data, y1 + dy_data)
        self.map_ax.set_xlim(self.view_xlim)
        self.map_ax.set_ylim(self.view_ylim)
        self.map_canvas.draw_idle()

    def _on_map_release(self, event: Any) -> None:
        was_panning = self._is_panning
        self._press_xy_px = None
        self._pan_start_xlim = None
        self._pan_start_ylim = None
        self._is_panning = False

        if was_panning or self._is_readonly():
            return
        if event.inaxes != self.map_ax or event.button != 1:
            return
        if event.xdata is None or event.ydata is None or self.graph is None:
            return

        x, y = float(event.xdata), float(event.ydata)
        if self._picking_epicenter:
            self._picking_epicenter = False
            self._on_mode_changed(self.interaction_mode)
            self._run_earthquake_simulation(
                x, y, self._pending_epicenter_mw, auto_close_roads=self._pending_auto_close
            )
            return

        if self.interaction_mode == "Ekip Seç":
            nid = self._nearest_node(x, y)
            self.teams[self.active_team] = nid
            self.old_primary_route = None
            self._log(f"{self.active_team} konumu güncellendi (düğüm: {nid}).")
            self._recalculate_routes(keep_old=False)
        elif self.interaction_mode == "+ İhbar Ekle":
            nid = self._nearest_node(x, y)
            self._open_add_incident_dialog(nid, x, y)
        else:
            nearby_closed = self._find_nearby_closed_edge(x, y)
            if nearby_closed is not None:
                u, v, k = nearby_closed
                self._toggle_edge_closure(u, v, k)
            else:
                u, v, k = self._nearest_edge(x, y)
                self._toggle_edge_closure(u, v, k)

    def _find_nearby_closed_edge(
        self, x: float, y: float, max_px: float = 24.0
    ) -> Optional[Tuple[int, int, int]]:
        """Tıklanan nokta zaten kapalı bir yolun X işaretine yakınsa o kapalı kenarı döndürür."""
        if not self.closed_edges or self.graph is None:
            return None
        click_px = self.map_ax.transData.transform((x, y))
        best_edge: Optional[Tuple[int, int, int]] = None
        best_dist = max_px
        for u, v, k in self.closed_edges:
            if u in self.graph.nodes and v in self.graph.nodes:
                mx = (float(self.graph.nodes[u]["x"]) + float(self.graph.nodes[v]["x"])) * 0.5
                my = (float(self.graph.nodes[u]["y"]) + float(self.graph.nodes[v]["y"])) * 0.5
                mid_px = self.map_ax.transData.transform((mx, my))
                d = float(math.hypot(click_px[0] - mid_px[0], click_px[1] - mid_px[1]))
                if d <= best_dist:
                    best_dist = d
                    best_edge = (int(u), int(v), int(k) if k is not None else 0)
        return best_edge

    def _nearest_node(self, x: float, y: float) -> int:
        dists = (self.node_xy[:, 0] - x) ** 2 + (self.node_xy[:, 1] - y) ** 2
        return int(self.node_ids[int(np.argmin(dists))])

    def _nearest_edge(self, x: float, y: float) -> Tuple[int, int, int]:
        dists = (self.edge_midpoints[:, 0] - x) ** 2 + (self.edge_midpoints[:, 1] - y) ** 2
        return self.edge_list[int(np.argmin(dists))]

    def _unique_label_name(self, x: float, y: float) -> str:
        if not self.map_labels:
            base = f"Enkaz İhbarı"
        else:
            best = min(
                self.map_labels,
                key=lambda lbl: (float(lbl["lon"]) - x) ** 2 + (float(lbl["lat"]) - y) ** 2,
            )
            base = f"{best['name']} Yakını"

        existing = {str(i["mahalle_adi"]).lower() for i in self.incidents}
        if base.lower() not in existing:
            return base
        counter = 2
        while f"{base} #{counter}".lower() in existing:
            counter += 1
        return f"{base} #{counter}"

    def _center_node_of_region(self) -> int:
        """Bölgenin en büyük güçlü bağlı bileşeninin coğrafi merkezine en yakın düğümü döndürür."""
        assert self.graph is not None
        largest_scc = max(nx.strongly_connected_components(self.graph), key=len)
        sub_nodes = sorted(largest_scc)
        coords = np.array(
            [[float(self.graph.nodes[n]["x"]), float(self.graph.nodes[n]["y"])] for n in sub_nodes]
        )
        cx, cy = coords.mean(axis=0)
        dists = (coords[:, 0] - cx) ** 2 + (coords[:, 1] - cy) ** 2
        return int(sub_nodes[int(np.argmin(dists))])

    def _add_incident_record(self, node_id: int, data: Dict[str, Any]) -> None:
        """Yeni ihbarı kaydeder; haritada ekip yoksa otomatik ekip OLUŞTURMAZ, ihbar [Beklemede] kalır."""
        req_roles = list(
            data.get("required_roles")
            or data.get("gerekli_ekipler")
            or ["Arama-Kurtarma", "Sağlık (UMKE)", "İtfaiye / Ağır Araç"]
        )
        inc = {
            "mahalle_id": self._next_incident_id,
            "bolge": self.current_region,
            "node_id": node_id,
            **data,
            "gerekli_ekipler": req_roles,
            "required_roles": list(req_roles),
            "completed_roles": list(data.get("completed_roles") or []),
        }
        self._next_incident_id += 1
        self.incidents.append(inc)
        self.selected_incident_id = inc["mahalle_id"]
        self.old_primary_route = None
        self._rescore_active_incidents()
        self._log(
            f"+ İhbar eklendi: {inc['mahalle_adi']} "
            f"({inc['hasar_durumu_lbl']}, {inc['mahsur_kisi_lbl']})."
        )
        self._recalculate_routes(keep_old=False)

    def _open_add_incident_dialog(self, node_id: int, x: float, y: float) -> None:
        default_name = self._unique_label_name(x, y)
        dlg = IncidentDialog(self, default_name=default_name)
        self.wait_window(dlg)
        if dlg.result is None:
            return
        self._add_incident_record(node_id, dlg.result)

    def _toggle_edge_closure(self, u: int, v: int, k: int) -> None:
        assert self.graph is not None
        target = (u, v, k)
        closed_set = set(self.closed_edges)

        if target in closed_set:
            to_remove = {(u, v, k)}
            if self.graph.has_edge(v, u):
                for rk in self.graph[v][u].keys():
                    to_remove.add((v, u, int(rk)))
            self.closed_edges = [e for e in self.closed_edges if e not in to_remove]
            action_msg = f"Yol tekrar açıldı: {u} <-> {v}"
        else:
            self.closed_edges.append(target)
            if self.graph.has_edge(v, u):
                for rk in self.graph[v][u].keys():
                    rev = (v, u, int(rk))
                    if rev not in closed_set:
                        self.closed_edges.append(rev)
            action_msg = f"Yol kapatıldı (enkaz/engel): {u} <-> {v}"

        save_closed_edges(self.closed_edges, region=self.current_region)
        self._log(action_msg)
        self._recalculate_routes(keep_old=True)

    def _on_algo_changed(self, value: str) -> None:
        self.algorithm = "astar" if value == "A*" else "dijkstra"
        self._log(f"Rota algoritması: {value}")
        self._recalculate_routes(keep_old=False)

    def _on_main_road_toggled(self) -> None:
        self.prefer_main_roads = bool(self.main_road_var.get())
        durum = "AÇIK (Ağır Araç)" if self.prefer_main_roads else "KAPALI (En Kısa)"
        self._log(f"Ana Cadde Önceliği: {durum}")
        self._recalculate_routes(keep_old=False)

    def _on_mode_changed(self, value: str) -> None:
        self.interaction_mode = value
        cursor = "crosshair" if value in {"Ekip Seç", "+ İhbar Ekle"} else "hand2"
        self.map_canvas.get_tk_widget().configure(cursor=cursor)

    def _clear_closed_edges(self) -> None:
        self._cancel_demo_timer()
        self.closed_edges = []
        save_closed_edges([], region=self.current_region)
        self.old_primary_route = None
        self._log("Bölgedeki tüm kapalı yollar temizlendi (0 kapalı yol).")
        self._recalculate_routes(keep_old=False)
        self._update_kpis()
        self._redraw_map()

    def _clear_incidents(self) -> None:
        self._cancel_demo_timer()
        self.incidents = []
        self.scored_incidents = []
        self.incident_explanations = []
        self.selected_incident_id = None
        self.old_primary_route = None
        self.primary_route = None
        self.continuation_routes = []
        self._refresh_incident_panel()
        self._refresh_advisor_view()
        self._refresh_incident_panel()
        self._update_kpis()
        self._update_route_comparison()
        self._redraw_map()
        self._log("Tüm aktif enkaz ihbarları temizlendi.")

    # ------------------------------------------------------------------
    # ⚡ TATBİKAT / SİMÜLASYON & ÇOKLU DEPREM MERKEZ ÜSSÜ
    # ------------------------------------------------------------------
    def _start_earthquake_demo(self) -> None:
        if self.graph is None or self._is_readonly():
            return
        self._cancel_demo_timer()
        self.tabview.set("Saha Haritası (Çevrimdışı Dinamik Rota)")
        self.update_idletasks()

        dlg = SimulationDialog(self, epicenter_count=len(self.epicenters))
        self.wait_window(dlg)
        if dlg.result is None:
            return

        mode, mw, auto_close = dlg.result
        if mode == "clear":
            self.epicenters = []
            self._redraw_map()
            self._log("Haritadaki tüm deprem merkez üsleri temizlendi.")
            return

        if mode == "pick":
            self._picking_epicenter = True
            self._pending_epicenter_mw = mw
            self._pending_auto_close = auto_close
            self.map_canvas.get_tk_widget().configure(cursor="crosshair")
            self._log(
                f"⚡ Merkez üssü seçimi aktif (Mw {mw:.1f}): Haritada yeni deprem merkezine tıklayın."
            )
        else:
            center_nid = self._center_node_of_region()
            cx = float(self.graph.nodes[center_nid]["x"])
            cy = float(self.graph.nodes[center_nid]["y"])
            self._run_earthquake_simulation(cx, cy, mw, auto_close_roads=auto_close)

    def _run_earthquake_simulation(
        self, ex: float, ey: float, mw: float = 6.5, auto_close_roads: bool = False
    ) -> None:
        """
        Yeni deprem merkez üssünü listeye ekler (otomatik ekip/ihbar EKLEMEZ).
        Yalnızca auto_close_roads=True ise yakın yolları kapatır.
        """
        if self.graph is None:
            return
        self._cancel_demo_timer()
        self.tabview.set("Saha Haritası (Çevrimdışı Dinamik Rota)")

        ep_no = len(self.epicenters) + 1
        self.epicenters.append({"no": ep_no, "x": float(ex), "y": float(ey), "mw": float(mw)})

        closed_added = 0
        if auto_close_roads:
            edge_dists = (self.edge_midpoints[:, 0] - ex) ** 2 + (
                self.edge_midpoints[:, 1] - ey
            ) ** 2
            order = np.argsort(edge_dists)
            closed: List[Tuple[int, int, Optional[int]]] = list(self.closed_edges)
            closed_set = set(closed)
            added_undirected = set()

            for idx in order:
                if len(added_undirected) >= 6:
                    break
                u, v, k = self.edge_list[int(idx)]
                pair = (min(u, v), max(u, v))
                if pair in added_undirected:
                    continue
                added_undirected.add(pair)
                if (u, v, k) not in closed_set:
                    closed.append((u, v, k))
                    closed_set.add((u, v, k))
                if self.graph.has_edge(v, u):
                    for rk in self.graph[v][u].keys():
                        rev = (v, u, int(rk))
                        if rev not in closed_set:
                            closed.append(rev)
                            closed_set.add(rev)

            closed_added = len(added_undirected)
            self.old_primary_route = self.primary_route
            self.closed_edges = closed
            save_closed_edges(self.closed_edges, region=self.current_region)
            self._recalculate_routes(keep_old=False)
        else:
            self._redraw_map()

        if closed_added > 0:
            self._log(
                f"⚡ Deprem #{ep_no} (Mw {mw:.1f}) eklendi ve yakındaki {closed_added} yol kapatıldı."
            )
        else:
            self._log(
                f"⚡ Deprem #{ep_no} (Mw {mw:.1f}) haritaya eklendi (otomatik ekip/ihbar/yol kapatma yapılmadı)."
            )

    def _trigger_demo_collapse(self, initial_route: Dict[str, Any]) -> None:
        self._demo_after_id = None
        if self.graph is None:
            return

        edges = initial_route["edges"]
        if not edges:
            return
        mid = len(edges) // 2
        candidate_indices = [mid]
        if len(edges) >= 10:
            candidate_indices.append(min(len(edges) - 2, mid + 2))

        collapsed: List[Tuple[int, int, Optional[int]]] = []
        closed_segments_count = 0
        for idx in candidate_indices:
            u, v, k = edges[idx]
            trial = list(collapsed) + [(u, v, k)]
            if self.graph.has_edge(v, u):
                for rk in self.graph[v][u].keys():
                    trial.append((v, u, int(rk)))
            try:
                compute_route(
                    self.graph,
                    source=initial_route["source"],
                    target=initial_route["target"],
                    algorithm=self.algorithm,
                    closed_edges=trial,
                    prefer_main_roads=self.prefer_main_roads,
                )
                collapsed = trial
                closed_segments_count += 1
            except nx.NetworkXNoPath:
                if not collapsed:
                    collapsed = trial
                    closed_segments_count += 1

        self.old_primary_route = initial_route
        self.closed_edges = collapsed
        save_closed_edges(self.closed_edges, region=self.current_region)

        self._log(
            f"🚨 ENKAZ ÇÖKMESİ: {closed_segments_count} yol kapandı; alternatif yeşil rota hesaplandı!"
        )
        self._recalculate_routes(keep_old=False)

    def _reset_current_region(self) -> None:
        self._cancel_demo_timer()
        self.region_states.pop(self.current_region, None)
        self.teams = {DEFAULT_TEAM_CODE: None}
        self.team_types = {DEFAULT_TEAM_CODE: DEFAULT_TEAM_TYPE}
        self.team_statuses = {DEFAULT_TEAM_CODE: "Müsait"}
        self.active_team = DEFAULT_TEAM_CODE
        self._sync_team_menu()
        self.epicenters = []
        self._picking_epicenter = False
        self._pending_auto_close = False
        self._support_priority_teams.clear()
        self._manual_released_targets.clear()
        self.assignments = []
        self.support_assignments = []
        self.primary_assignment = None
        self.closed_edges = []
        save_closed_edges([], region=self.current_region)
        self.incidents = []
        self.completed_incidents = []
        self.selected_incident_id = None
        self.scored_incidents = []
        self.incident_explanations = []
        self.old_primary_route = None
        self.primary_route = None
        self.continuation_routes = []
        self.last_route_ms = None
        self.view_xlim = None
        self.view_ylim = None
        self._refresh_incident_panel()
        self._refresh_advisor_view()
        self._refresh_incident_panel()
        self._update_kpis()
        self._update_route_comparison()
        self._redraw_map()
        self._log("Bölge görünümü, ekipler, ihbarlar ve kapalı yollar sıfırlandı.")

    def save_session_to_path(self, file_path: Path) -> Path:
        """Aktif tüm ilçe oturumlarını (ekipler, ihbarlar, kapalı yollar, merkez üsleri) JSON olarak kaydeder."""
        self._save_current_region_state()
        serializable_regions: Dict[str, Any] = {}
        for rkey, st in self.region_states.items():
            serializable_regions[rkey] = {
                "teams": {k: (int(v) if v is not None else None) for k, v in st["teams"].items()},
                "team_types": dict(st.get("team_types", {})),
                "team_statuses": dict(st.get("team_statuses", {})),
                "active_team": str(st["active_team"]),
                "closed_edges": [
                    [int(e[0]), int(e[1]), int(e[2]) if len(e) > 2 and e[2] is not None else None]
                    for e in st.get("closed_edges", [])
                ],
                "incidents": list(st.get("incidents", [])),
                "completed_incidents": list(st.get("completed_incidents", [])),
                "selected_incident_id": st.get("selected_incident_id"),
                "epicenters": list(st.get("epicenters", [])),
            }

        payload = {
            "version": 1,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "current_region": self.current_region,
            "algorithm": self.algorithm,
            "prefer_main_roads": bool(self.prefer_main_roads),
            "next_incident_id": int(self._next_incident_id),
            "region_states": serializable_regions,
        }
        out = Path(file_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return out

    def load_session_from_path(self, file_path: Path) -> None:
        """Kaydedilmiş .json oturum dosyasından tüm ilçe durumlarını geri yükler."""
        in_path = Path(file_path)
        with in_path.open("r", encoding="utf-8") as f:
            payload = json.load(f)

        loaded_regions: Dict[str, Dict[str, Any]] = {}
        for rkey, st in (payload.get("region_states") or {}).items():
            if rkey not in REGION_KEY_TO_DISPLAY:
                continue
            closed = [
                (int(e[0]), int(e[1]), int(e[2]) if len(e) > 2 and e[2] is not None else None)
                for e in st.get("closed_edges", [])
            ]
            loaded_regions[rkey] = {
                "teams": {str(k): (int(v) if v is not None else None) for k, v in (st.get("teams") or {}).items()},
                "team_types": dict(st.get("team_types") or {}),
                "team_statuses": dict(st.get("team_statuses") or {}),
                "active_team": str(st.get("active_team") or DEFAULT_TEAM_CODE),
                "closed_edges": closed,
                "incidents": [dict(i) for i in (st.get("incidents") or [])],
                "completed_incidents": [dict(c) for c in (st.get("completed_incidents") or [])],
                "selected_incident_id": st.get("selected_incident_id"),
                "old_primary_route": None,
                "epicenters": [dict(e) for e in (st.get("epicenters") or [])],
                "view_xlim": None,
                "view_ylim": None,
            }

        self.region_states = loaded_regions
        self._next_incident_id = int(payload.get("next_incident_id", self._next_incident_id))
        algo = str(payload.get("algorithm", "astar"))
        if algo in ("astar", "dijkstra"):
            self.algorithm = algo
            self.algo_seg.set("A*" if algo == "astar" else "Dijkstra")
        self.prefer_main_roads = bool(payload.get("prefer_main_roads", True))
        self.main_road_var.set(self.prefer_main_roads)

        target_region = str(payload.get("current_region", DEFAULT_REGION))
        if target_region not in REGION_KEY_TO_DISPLAY:
            target_region = DEFAULT_REGION
        self.region_menu.set(REGION_KEY_TO_DISPLAY[target_region])
        self._load_region(target_region)
        self._log(f"📂 Oturum yüklendi: {in_path.name}")

    def _save_session_json(self) -> None:
        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        default_name = f"oturum_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
        chosen = filedialog.asksaveasfilename(
            parent=self,
            title="AFETNET-Lite Oturumu Kaydet",
            initialdir=str(EXPORTS_DIR),
            initialfile=default_name,
            defaultextension=".json",
            filetypes=[("AFETNET Oturum Dosyası", "*.json"), ("Tüm Dosyalar", "*.*")],
        )
        if not chosen:
            return
        try:
            saved_path = self.save_session_to_path(Path(chosen))
            self._log(f"💾 Oturum kaydedildi: {saved_path.name}")
            messagebox.showinfo(
                "Oturum Kaydedildi",
                f"Aktif saha oturumu kaydedildi:\n\n{saved_path}",
                parent=self,
            )
        except Exception as exc:
            messagebox.showerror("Kayıt Hatası", f"Oturum kaydedilemedi:\n{exc}", parent=self)

    def _load_session_json(self) -> None:
        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        chosen = filedialog.askopenfilename(
            parent=self,
            title="AFETNET-Lite Oturumu Yükle",
            initialdir=str(EXPORTS_DIR),
            filetypes=[("AFETNET Oturum Dosyası", "*.json"), ("Tüm Dosyalar", "*.*")],
        )
        if not chosen:
            return
        try:
            self.load_session_from_path(Path(chosen))
            messagebox.showinfo(
                "Oturum Yüklendi",
                f"Oturum başarıyla geri yüklendi:\n\n{Path(chosen).name}",
                parent=self,
            )
        except Exception as exc:
            messagebox.showerror("Yükleme Hatası", f"Oturum yüklenemedi:\n{exc}", parent=self)

    # ------------------------------------------------------------------
    # Sekme 2: Komuta Danışmanı Güncelleme
    # ------------------------------------------------------------------
    def _on_advisor_view_changed(self, value: str) -> None:
        self.advisor_view_mode = value
        self._refresh_advisor_view()

    def _short_team_code(self, code: str) -> str:
        return (
            code.replace("AFAD-AK-", "AK-")
            .replace("İTFAİYE-", "İTF-")
            .replace("AFAD-", "")
        )

    def _format_target_teams_summary(self, mahalle_id: int, hedef_no: Optional[int]) -> str:
        if hedef_no is None:
            return "—"
        parts: List[str] = []
        for a in self.assignments:
            if int(a["target_id"]) == mahalle_id:
                st = self.team_statuses.get(a["team"], "Yolda")
                st_txt = "DESTEK!" if st == "Destek Gerekli" else st
                parts.append(f"{self._short_team_code(a['team'])} ({st_txt})")
        for s in self.support_assignments:
            if s.get("hedef_no") == hedef_no:
                parts.append(f"{self._short_team_code(s['team'])} (Destek)")
        return ", ".join(parts) if parts else "Beklemede"

    def _refresh_advisor_view(self) -> None:
        prev_sel = self.tree.selection()
        prev_sel_id = prev_sel[0] if prev_sel else None

        for item in self.tree.get_children():
            self.tree.delete(item)
        self._advisor_lookup = {}

        if self.advisor_view_mode == "Aktif Enkaz İhbarları":
            self.advisor_table_title.configure(
                text=f"Aktif Enkaz İhbarları ({len(self.incident_explanations)} hedef)"
            )
            explanations = self.incident_explanations
            rows_by_id = {
                int(r["mahalle_id"]): pd.Series(r) for r in self.scored_incidents
            }
        else:
            display_name = REGION_KEY_TO_DISPLAY[self.current_region]
            self.advisor_table_title.configure(
                text=f"Bölge Geneli — {display_name} ({len(self.region_explanations)} mahalle)"
            )
            explanations = self.region_explanations
            rows_by_id = (
                {int(r["mahalle_id"]): r for _, r in self.region_eval_df.iterrows()}
                if self.region_eval_df is not None
                else {}
            )

        disagreement_count = 0
        for exp in explanations:
            mid = int(exp["mahalle_id"])
            row_s = rows_by_id.get(mid)
            if row_s is None:
                continue
            self._advisor_lookup[mid] = (exp, row_s)
            has_warn = exp["uyusmazlik_var"]
            if has_warn:
                disagreement_count += 1
            hedef_no = int(exp["hedef_no"]) if "hedef_no" in exp else None
            rank_str = f"HEDEF {hedef_no}" if hedef_no is not None else f"#{exp['topsis_sirasi']}"
            teams_str = self._format_target_teams_summary(mid, hedef_no)
            self.tree.insert(
                "",
                "end",
                iid=str(mid),
                values=(
                    rank_str,
                    exp["mahalle_adi"],
                    f"{exp['topsis_skoru']:.3f}",
                    exp["ml_tahmin_sinifi"],
                    teams_str,
                    "⚠ Uyuşmazlık" if has_warn else "✓ Uyumlu",
                ),
                tags=("warn" if has_warn else "normal",),
            )

        self.disagreement_count_lbl.configure(text=f"⚠ Uyuşmazlık: {disagreement_count}")

        if explanations:
            if prev_sel_id is not None and int(prev_sel_id) in self._advisor_lookup:
                target_iid = prev_sel_id
            else:
                target_iid = str(int(explanations[0]["mahalle_id"]))
            self.tree.selection_set(target_iid)
            self.tree.see(target_iid)
            self._show_advisor_detail(int(target_iid))
        else:
            self._show_empty_advisor_card()

    def _on_advisor_row_selected(self, _event: Any) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        self._show_advisor_detail(int(sel[0]))

    def _show_empty_advisor_card(self) -> None:
        self.urgency_badge.configure(text="BEKLENİYOR", fg_color="#334155", text_color="#FFFFFF")
        self.detail_name_lbl.configure(text="Aktif Enkaz İhbarı Yok")
        self.detail_sub_lbl.configure(
            text="Haritadan '+ İhbar Ekle' veya '⚡ DEPREM BAŞLAT' kullanın."
        )
        self.action_lbl.configure(
            text="İpucu: 200 mahallenin genel analizini görmek için yukarıdan 'Bölge Geneli' görünümünü seçebilirsiniz.",
            text_color=CYAN_ACCENT,
        )
        for lbl in (self.stat_nufus, self.stat_hasar, self.stat_erisim, self.stat_bina):
            lbl.configure(text="—")
        self.advisor_team_lbl.configure(
            text="• Henüz aktif hedef ataması yok.",
            text_color=TEXT_MUTED,
        )
        self.reason_box.configure(fg_color=CARD_ALT, border_width=1, border_color=BORDER_COLOR)
        self.reason_title_lbl.configure(
            text="TOPSIS vs. Yapay Zeka (ML) Gerekçesi", text_color=TEXT_MUTED
        )
        self.reason_bullets_lbl.configure(
            text="• Aktif bir enkaz ihbarı eklendiğinde karar gerekçesi burada özetlenir.",
            text_color=TEXT_MUTED,
        )

    def _show_advisor_detail(self, mahalle_id: int) -> None:
        item = self._advisor_lookup.get(mahalle_id)
        if item is None:
            return
        exp, row = item

        cls = str(exp["ml_tahmin_sinifi"])
        color = CLASS_COLORS.get(cls, CYAN_ACCENT)
        txt_col = "#0F172A" if cls == "Orta" else "#FFFFFF"
        rank_prefix = (
            f"HEDEF {exp['hedef_no']} — "
            if "hedef_no" in exp
            else f"#{exp['topsis_sirasi']} — "
        )

        self.urgency_badge.configure(text=cls.upper(), fg_color=color, text_color=txt_col)
        self.detail_name_lbl.configure(text=f"{rank_prefix}{exp['mahalle_adi']}")
        self.detail_sub_lbl.configure(
            text=f"TOPSIS Skoru: {exp['topsis_skoru']:.3f}   •   Yapay Zeka Güveni: %{exp['ml_guven'] * 100:.0f}"
        )
        self.action_lbl.configure(text=CLASS_ACTIONS.get(cls, ""), text_color=color)

        self.stat_nufus.configure(
            text=str(row.get("mahsur_kisi_lbl", f"{int(row['nufus']):,}"))
        )
        self.stat_hasar.configure(
            text=str(row.get("hasar_durumu_lbl", f"{int(row['hasar_ihbari'])} ihbar"))
        )
        self.stat_erisim.configure(
            text=str(row.get("ulasim_durumu_lbl", f"{float(row['erisilebilirlik']):.1f}/10"))
        )
        self.stat_bina.configure(
            text=str(row.get("bina_durumu_lbl", f"{float(row['ort_bina_yasi']):.0f} yıl"))
        )

        if "hedef_no" in exp:
            hno = int(exp["hedef_no"])
            team_lines: List[str] = []
            has_destek = False
            for a in self.assignments:
                if int(a["target_id"]) == mahalle_id:
                    st = self.team_statuses.get(a["team"], "Yolda")
                    dist_m = float(a["route"]["total_length_m"])
                    eta = _format_eta(dist_m)
                    if st == "Destek Gerekli":
                        has_destek = True
                        team_lines.append(
                            f"🚨 {a['team']} — DESTEK GEREKLİ  •  {dist_m:.0f} m ({eta})"
                        )
                    else:
                        team_lines.append(
                            f"• {a['team']} — {st}  •  {dist_m:.0f} m ({eta})"
                        )
            for s in self.support_assignments:
                if s.get("hedef_no") == hno:
                    dist_m = float(s["route"]["total_length_m"])
                    eta = _format_eta(dist_m)
                    team_lines.append(
                        f"🆘 {s['team']} — Destek Yolda  •  {dist_m:.0f} m ({eta})"
                    )
            if team_lines:
                self.advisor_team_lbl.configure(
                    text="\n".join(team_lines),
                    text_color=RED_ALERT if has_destek else NEON_GREEN,
                )
            elif self.has_unreachable_route:
                self.advisor_team_lbl.configure(
                    text="⚠ Ulaşılabilir rota yok — alternatif ekip veya yol açılması gerekli",
                    text_color=RED_ALERT,
                )
            else:
                self.advisor_team_lbl.configure(
                    text="• Beklemede — Bu hedefe henüz uygun/müsait ekip yönlendirilmedi.",
                    text_color=TEXT_MUTED,
                )
        else:
            self.advisor_team_lbl.configure(
                text="• Bölge geneli analiz satırı (aktif saha ataması yok).",
                text_color=TEXT_MUTED,
            )

        if exp["uyusmazlik_var"]:
            self.reason_box.configure(
                fg_color=AMBER_BG, border_width=2, border_color=AMBER_WARN
            )
            self.reason_title_lbl.configure(
                text="⚠ UYUŞMAZLIK UYARISI — İki Yöntem Farklı Öncelik Öngörüyor",
                text_color=AMBER_WARN,
            )
            bullets = (
                f"• TOPSIS: {exp['topsis_gerekcesi'].replace('TOPSIS gerekçesi: ', '')}\n"
                f"• Yapay Zeka (ML): {exp['ml_gerekcesi'].replace('ML gerekçesi: ', '')}\n"
                f"• Matematiksel model (TOPSIS) ile Yapay Zeka (ML) farklı öncelik öngördü — "
                f"nihai karar saha komutanına bırakılmıştır."
            )
            self.reason_bullets_lbl.configure(text=bullets, text_color="#FEF3C7")
        else:
            self.reason_box.configure(
                fg_color=CARD_ALT, border_width=1, border_color=NEON_GREEN_DARK
            )
            self.reason_title_lbl.configure(
                text="✓ TOPSIS ve Yapay Zeka (ML) Aynı Öncelikte Uzlaştı",
                text_color=NEON_GREEN,
            )
            bullets = (
                f"• Karar Gerekçesi: {exp['gerekce_metni']}\n"
                f"• Kırılgan Nüfus (Yaşlı/Çocuk): %{float(row['yasli_cocuk_orani']) * 100:.1f}"
            )
            self.reason_bullets_lbl.configure(text=bullets, text_color=TEXT_PRIMARY)

    def _draw_feature_importance_chart(self) -> None:
        metrics = self.model_bundle["metrics"]
        acc = float(metrics["accuracy"]) * 100.0
        importances: Dict[str, float] = metrics["feature_importances"]
        sorted_items = sorted(importances.items(), key=lambda kv: kv[1])

        labels = [FEATURE_LABELS_TR.get(k, k).title() for k, _ in sorted_items]
        values = [v * 100.0 for _, v in sorted_items]

        ax = self.fi_ax
        ax.clear()
        ax.set_facecolor(CARD_BG)

        colors = ["#38BDF8", "#60A5FA", "#818CF8", "#F59E0B", "#22C55E"]
        bars = ax.barh(labels, values, color=colors[: len(labels)], height=0.58)
        for bar, val in zip(bars, values):
            ax.text(
                val + 0.7,
                bar.get_y() + bar.get_height() / 2.0,
                f"%{val:.1f}",
                va="center",
                ha="left",
                color=TEXT_PRIMARY,
                fontsize=9,
                fontweight="bold",
            )

        ax.set_xlim(0, max(values) * 1.24)
        ax.set_title(
            f"Random Forest Özellik Önemleri (Test Doğruluğu: %{acc:.2f})",
            color=TEXT_PRIMARY,
            fontsize=10.0,
            fontweight="bold",
            pad=8,
        )
        ax.tick_params(axis="x", colors=TEXT_MUTED, labelsize=8.5)
        ax.tick_params(axis="y", colors=TEXT_PRIMARY, labelsize=9.0)
        ax.grid(axis="x", color=BORDER_COLOR, linestyle="--", linewidth=0.6, alpha=0.6)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        for spine in ("left", "bottom"):
            ax.spines[spine].set_color(BORDER_COLOR)

        self.fi_fig.tight_layout()
        self.fi_canvas.draw_idle()


def main() -> None:
    parser = argparse.ArgumentParser(description="AFETNET-Lite masaüstü arayüzü")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Tüm yeni saha özelliklerini çevrimdışı doğrular ve kapatır.",
    )
    args = parser.parse_args()

    app = AfetnetApp()
    if args.smoke_test:
        app._headless_smoke = True

        def _finish_smoke() -> None:
            # 1) Hiç ekip konumlandırılmamışken ihbar ekle -> OTOMATİK EKİP OLUŞTURULMAMALI, [Beklemede] kalmalı!
            n_target1 = int(app.node_ids[5])
            app._add_incident_record(
                n_target1,
                {
                    "mahalle_adi": "Kritik Enkaz",
                    "gerekli_ekipler": ["Arama-Kurtarma", "Sağlık (UMKE)"],
                    **_field_choices_to_features(
                        "Çok Ağır / Yıkım", "Çok (20+)", "Çok Zor / Dar", "Eski / Riskli Bina"
                    ),
                },
            )
            assert all(v is None for v in app.teams.values()), "Otomatik ekip konumlandırılmamalı!"
            assert len(app.assignments) == 0, "Ekip yokken atama yapılmamalı!"

            # 2) Kullanıcı 3 farklı uzmanlık ekibini manuel konumlandırsın -> sadece işaretli 2 uzmanlık atanmalı!
            app.teams["AFAD-AK-01"] = int(app.node_ids[-10])
            umke = app._create_team_of_type("Sağlık (UMKE)")
            app.teams[umke] = int(app.node_ids[15])
            itf = app._create_team_of_type("İtfaiye / Ağır Araç")
            app.teams[itf] = int(app.node_ids[-20])
            app._recalculate_routes(keep_old=False)

            h1_teams = {a["team"] for a in app.assignments if a["hedef_no"] == 1}
            assert h1_teams == {"AFAD-AK-01", "UMKE-01"}, f"Sadece işaretli uzmanlıklar atanmalı: {h1_teams}"

            # 3) QR kod üretimi doğrulaması
            qr = qrcode.QRCode(box_size=4, border=1)
            qr.add_data("http://127.0.0.1:8080/")
            qr.make(fit=True)
            img = qr.make_image().convert("RGB")
            assert img.size[0] > 0

            print(
                f"SMOKE TEST BASARILI | Otomatik Ekip Yok: OK | "
                f"Secili Uzmanliklar: {sorted(h1_teams)} | QR Kod: {img.size}"
            )
            app._reset_current_region()
            app.destroy()

        app.after(400, _finish_smoke)
    app.mainloop()


if __name__ == "__main__":
    main()
