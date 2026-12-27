"""AFETNET-Lite İnternetsiz Yerel Ağ (LAN / Hotspot) Ekip & Gönüllü Sunucusu."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
from typing import Any, Callable, Dict, Optional

DEFAULT_TEAM_PIN = "2525"
VALID_TEAM_STATUSES = {"Müsait", "Yolda", "Müdahalede", "Destek Gerekli"}


def get_local_ip() -> str:
    """Bilgisayarın yerel ağ (Wi-Fi / Hotspot) IP adresini bulur (internet gerekmez)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    try:
        host_ip = socket.gethostbyname(socket.gethostname())
        if host_ip:
            return host_ip
    except OSError:
        pass
    return "127.0.0.1"


LANDING_HTML = """<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AFETNET-Lite — Yerel Ağ Portalı</title>
<style>
  body { margin:0; font-family: 'Segoe UI', system-ui, sans-serif; background:#0F172A; color:#F8FAFC; display:flex; align-items:center; justify-content:center; min-height:100vh; padding:16px; box-sizing:border-box; }
  .card { background:#1E293B; border:1px solid #334155; border-radius:16px; padding:28px; max-width:440px; width:100%; text-align:center; }
  h1 { margin:0 0 6px; font-size:24px; }
  .badge { display:inline-block; background:#064E3B; color:#6EE7B7; border:1px solid #22C55E; border-radius:999px; padding:4px 12px; font-size:12px; font-weight:700; margin-bottom:18px; }
  p { color:#94A3B8; font-size:14px; margin:0 0 22px; line-height:1.5; }
  a.btn { display:block; text-decoration:none; padding:15px 18px; border-radius:10px; font-weight:700; font-size:15px; margin-bottom:12px; color:#fff; }
  .ekip { background:#2563EB; }
  .gonullu { background:#0F766E; }
</style>
</head>
<body>
  <div class="card">
    <h1>AFETNET-Lite</h1>
    <div class="badge">● YEREL AĞ (İNTERNETSİZ LAN)</div>
    <p>Komuta Merkezi dizüstü bilgisayarına yerel Wi-Fi / Hotspot üzerinden bağlısınız. Rolünüzü seçin:</p>
    <a class="btn ekip" href="/ekip">🚑 Saha Ekibi Ekranı (Görev & Destek)</a>
    <a class="btn gonullu" href="/gonullu">🦺 Gönüllü Ekranı (İzleme & İhbar Gönder)</a>
  </div>
</body>
</html>
"""

EKIP_HTML = """<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AFETNET-Lite — Saha Ekibi</title>
<style>
  * { box-sizing:border-box; }
  body { margin:0; font-family:'Segoe UI',system-ui,sans-serif; background:#0F172A; color:#F8FAFC; padding:14px; }
  .wrap { max-width:520px; margin:0 auto; }
  .top { display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; }
  .top h2 { margin:0; font-size:18px; }
  .pill { background:#064E3B; color:#6EE7B7; border:1px solid #22C55E; border-radius:999px; padding:3px 10px; font-size:11px; font-weight:700; }
  .card { background:#1E293B; border:1px solid #334155; border-radius:12px; padding:14px; margin-bottom:12px; }
  label { display:block; font-size:12px; color:#94A3B8; margin-bottom:6px; font-weight:700; }
  select, input { width:100%; padding:11px; border-radius:8px; background:#0F172A; color:#38BDF8; border:1px solid #334155; font-size:16px; font-weight:700; }
  .mission { font-size:16px; font-weight:700; margin:6px 0; color:#22C55E; }
  .sub { font-size:13px; color:#CBD5E1; line-height:1.5; }
  .route-box { margin-top:8px; padding:8px 10px; border-radius:8px; background:#0F172A; border:1px solid #334155; font-size:12px; color:#93C5FD; line-height:1.45; }
  .route-box strong { color:#38BDF8; display:block; margin-bottom:2px; font-size:11px; text-transform:uppercase; }
  .warn-box { margin-top:8px; padding:10px 12px; border-radius:8px; background:#450A0A; border:1px solid #EF4444; color:#FECACA; font-size:13px; font-weight:700; line-height:1.4; }
  .grid { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:12px; }
  button { border:none; border-radius:10px; padding:14px 10px; font-size:14px; font-weight:700; color:#fff; cursor:pointer; }
  button:disabled { opacity:0.38; cursor:not-allowed; }
  .unplaced-box { margin-top:10px; padding:10px 12px; border-radius:8px; background:#451A03; border:1px solid #F59E0B; color:#FDE68A; font-size:13px; font-weight:700; line-height:1.45; }
  .b-login { width:100%; background:#2563EB; margin-top:12px; font-size:15px; }
  .b-yolda { background:#0284C7; }
  .b-mudahale { background:#D97706; }
  .b-destek { background:#DC2626; }
  .b-tamam { background:#15803D; grid-column:span 2; font-size:15px; }
  .toast { margin-top:10px; font-size:13px; color:#6EE7B7; min-height:20px; }
  .err { margin-top:10px; font-size:13px; color:#FCA5A5; font-weight:700; min-height:20px; }
  a.back { color:#94A3B8; font-size:12px; text-decoration:none; }
  .hidden { display:none; }
</style>
</head>
<body>
<div class="wrap">
  <div class="top">
    <h2>🚑 Saha Ekibi Ekranı</h2>
    <span class="pill" id="regionBadge">Bağlanıyor...</span>
  </div>

  <div id="pinGate" class="card">
    <label for="pinInput">🔐 YETKİLİ SAHA EKİBİ GİRİŞ PIN'İ</label>
    <p style="font-size:13px;color:#94A3B8;margin:0 0 10px;">Devam etmek için Komuta Merkezinin paylaştığı 4 haneli ekip PIN kodunu girin.</p>
    <input id="pinInput" type="password" inputmode="numeric" maxlength="8" placeholder="PIN kodunu girin" onkeydown="if(event.key==='Enter') verifyPin()">
    <button class="b-login" onclick="verifyPin()">Giriş Yap</button>
    <div class="err" id="pinErr"></div>
  </div>

  <div id="teamPanel" class="hidden">
    <div class="card">
      <label for="teamSelect">Ekibinizi Seçin</label>
      <select id="teamSelect" onchange="render()"></select>
      <div style="margin-top:10px;font-size:13px;color:#94A3B8;">Mevcut Durum: <strong id="statusTxt" style="color:#F8FAFC;">—</strong></div>
      <div class="unplaced-box hidden" id="unplacedWarn">⚠ Ekibiniz henüz Komuta Merkezi tarafından haritada konumlandırılmadı.</div>
    </div>
    <div class="card">
      <label>AKTİF GÖREV / ROTA BİLGİSİ</label>
      <div class="mission" id="missionTitle">Görev bekleniyor...</div>
      <div class="sub" id="missionDetail">Komuta Merkezinden atama bekleniyor.</div>
      <div class="route-box hidden" id="routeSummaryBox">
        <strong>🛣 Rota Özeti (Güzergâh)</strong>
        <span id="routeSummaryTxt"></span>
      </div>
      <div class="warn-box hidden" id="unreachableWarn">⚠ Ulaşılabilir rota yok — alternatif ekip veya yol açılması gerekli</div>
    </div>
    <div class="card">
      <label>KOMUTA MERKEZİNE ANLIK BİLDİRİM</label>
      <div class="grid">
        <button class="b-yolda action-btn" onclick="sendStatus('Yolda')">🚗 Yoldayız</button>
        <button class="b-mudahale action-btn" onclick="sendStatus('Müdahalede')">🛠 Müdahaledeyiz</button>
        <button class="b-destek action-btn" onclick="sendStatus('Destek Gerekli')" style="grid-column:span 2;">🚨 DESTEK GEREKLİ (Acil)</button>
        <button class="b-tamam action-btn" onclick="completeTask()">✓ Görev Tamamlandı (Sonraki Hedefe Geç)</button>
      </div>
      <div class="toast" id="toast"></div>
    </div>
  </div>
  <a class="back" href="/">← Rol Seçimine Dön</a>
</div>
<script>
let lastState = null;
let verifiedPin = sessionStorage.getItem('afetnet_team_pin') || '';

function escHtml(s) {
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

function unlockUI() {
  document.getElementById('pinGate').classList.add('hidden');
  document.getElementById('teamPanel').classList.remove('hidden');
  poll();
}

async function verifyPin() {
  const pin = document.getElementById('pinInput').value.trim();
  const errEl = document.getElementById('pinErr');
  errEl.textContent = '';
  try {
    const r = await fetch('/api/verify_pin', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({pin})
    });
    if (r.ok) {
      verifiedPin = pin;
      sessionStorage.setItem('afetnet_team_pin', pin);
      unlockUI();
    } else {
      errEl.textContent = 'Hatalı PIN — Yalnızca yetkili saha ekipleri erişebilir';
    }
  } catch (e) {
    errEl.textContent = 'Komuta Merkezine bağlanılamadı.';
  }
}

async function poll() {
  try {
    const r = await fetch('/api/state');
    lastState = await r.json();
    document.getElementById('regionBadge').textContent = lastState.region_display || 'LAN';
    if (!verifiedPin) return;
    const sel = document.getElementById('teamSelect');
    const prev = sel.value;
    const teams = Object.keys(lastState.teams || {});
    if (sel.options.length !== teams.length) {
      sel.innerHTML = teams.map(t => `<option value="${escHtml(t)}">${escHtml(t)}</option>`).join('');
      if (prev && teams.includes(prev)) sel.value = prev;
    }
    render();
  } catch (e) {}
}
function render() {
  if (!lastState) return;
  const team = document.getElementById('teamSelect').value;
  const teamNode = (lastState.teams || {})[team];
  const isPlaced = teamNode !== null && teamNode !== undefined;
  const st = (lastState.team_statuses || {})[team] || 'Müsait';
  document.getElementById('statusTxt').textContent = isPlaced ? st : 'Konumlandırılmadı';

  const unplacedEl = document.getElementById('unplacedWarn');
  document.querySelectorAll('.action-btn').forEach(btn => { btn.disabled = !isPlaced; });
  if (!isPlaced) {
    unplacedEl.classList.remove('hidden');
  } else {
    unplacedEl.classList.add('hidden');
  }

  const asgn = (lastState.assignments || []).find(a => a.team === team);
  const sup = (lastState.support_assignments || []).find(s => s.team === team);
  const titleEl = document.getElementById('missionTitle');
  const detEl = document.getElementById('missionDetail');
  const rBox = document.getElementById('routeSummaryBox');
  const rTxt = document.getElementById('routeSummaryTxt');
  const uWarn = document.getElementById('unreachableWarn');
  const unreachableList = lastState.unreachable_teams || [];
  const isUnreachable = isPlaced && (unreachableList.includes(team) || (lastState.has_unreachable_route && !asgn && !sup));

  if (!isPlaced) {
    titleEl.style.color = '#F59E0B';
    titleEl.textContent = 'Konumlandırma Bekleniyor';
    detEl.textContent = 'Komuta Merkezi ekibinizi haritaya yerleştirdiğinde görev ve durum butonları aktif olacaktır.';
    rBox.classList.add('hidden');
    uWarn.classList.add('hidden');
    return;
  }

  if (asgn) {
    titleEl.style.color = '#22C55E';
    titleEl.textContent = `HEDEF ${asgn.hedef_no}: ${asgn.target_name}`;
    detEl.textContent = `Mesafe: ${Math.round(asgn.length_m)} m | Tahmini Varış: ${asgn.eta} | Kapalı yol: ${lastState.closed_count}`;
    if (asgn.street_summary) {
      rTxt.textContent = asgn.street_summary;
      rBox.classList.remove('hidden');
    } else {
      rBox.classList.add('hidden');
    }
    uWarn.classList.add('hidden');
  } else if (sup) {
    titleEl.style.color = '#F43F5E';
    titleEl.textContent = `🆘 DESTEK GÖREVİ: ${sup.support_label}`;
    detEl.textContent = `Mesafe: ${Math.round(sup.length_m)} m | Tahmini Varış: ${sup.eta}`;
    if (sup.street_summary) {
      rTxt.textContent = sup.street_summary;
      rBox.classList.remove('hidden');
    } else {
      rBox.classList.add('hidden');
    }
    uWarn.classList.add('hidden');
  } else {
    titleEl.style.color = isUnreachable ? '#EF4444' : '#94A3B8';
    titleEl.textContent = isUnreachable ? 'Rota Hesaplanamadı' : 'Atanmış aktif görev yok';
    detEl.textContent = `Bölgede ${lastState.incidents.length} aktif ihbar, ${lastState.closed_count} kapalı yol var.`;
    rBox.classList.add('hidden');
    if (isUnreachable) {
      uWarn.classList.remove('hidden');
    } else {
      uWarn.classList.add('hidden');
    }
  }
}
async function sendStatus(status) {
  const team = document.getElementById('teamSelect').value;
  const r = await fetch('/api/team_status', {
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body: JSON.stringify({team, status, pin: verifiedPin})
  });
  if (r.status === 403) {
    sessionStorage.removeItem('afetnet_team_pin');
    location.reload();
    return;
  }
  if (!r.ok) {
    const errData = await r.json().catch(() => ({}));
    document.getElementById('toast').style.color = '#FCD34D';
    document.getElementById('toast').textContent = errData.error || 'İşlem reddedildi.';
    return;
  }
  document.getElementById('toast').style.color = '#6EE7B7';
  document.getElementById('toast').textContent = `Komuta Merkezine iletildi: ${team} → ${status}`;
  setTimeout(poll, 350);
}
async function completeTask() {
  const team = document.getElementById('teamSelect').value;
  const r = await fetch('/api/complete_task', {
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body: JSON.stringify({team, pin: verifiedPin})
  });
  if (r.status === 403) {
    sessionStorage.removeItem('afetnet_team_pin');
    location.reload();
    return;
  }
  if (!r.ok) {
    const errData = await r.json().catch(() => ({}));
    document.getElementById('toast').style.color = '#FCD34D';
    document.getElementById('toast').textContent = errData.error || 'İşlem reddedildi.';
    return;
  }
  document.getElementById('toast').style.color = '#6EE7B7';
  document.getElementById('toast').textContent = `✓ ${team} görev tamamlama bildirimi gönderildi!`;
  setTimeout(poll, 450);
}

if (verifiedPin) {
  unlockUI();
} else {
  poll();
}
setInterval(poll, 2500);
</script>
</body>
</html>
"""

GONULLU_HTML = """<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AFETNET-Lite — Gönüllü & Saha İhbarı</title>
<style>
  * { box-sizing:border-box; }
  body { margin:0; font-family:'Segoe UI',system-ui,sans-serif; background:#0F172A; color:#F8FAFC; padding:14px; }
  .wrap { max-width:560px; margin:0 auto; }
  .top { display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; }
  .top h2 { margin:0; font-size:18px; }
  .pill { background:#1E293B; color:#FCD34D; border:1px solid #F59E0B; border-radius:999px; padding:3px 10px; font-size:11px; font-weight:700; }
  .card { background:#1E293B; border:1px solid #334155; border-radius:12px; padding:14px; margin-bottom:12px; }
  h3 { margin:0 0 8px; font-size:14px; color:#38BDF8; }
  label { display:block; font-size:12px; color:#94A3B8; margin:8px 0 4px; font-weight:700; }
  input, select { width:100%; padding:9px; border-radius:8px; background:#0F172A; color:#F8FAFC; border:1px solid #334155; font-size:14px; }
  button { width:100%; margin-top:12px; background:#F97316; color:#fff; border:none; border-radius:10px; padding:13px; font-size:15px; font-weight:700; cursor:pointer; }
  button.b-road { background:#DC2626; }
  ul { margin:0; padding-left:18px; font-size:13px; line-height:1.6; color:#CBD5E1; }
  .toast { margin-top:8px; font-size:13px; color:#6EE7B7; min-height:20px; }
  a.back { color:#94A3B8; font-size:12px; text-decoration:none; }
</style>
</head>
<body>
<div class="wrap">
  <div class="top">
    <h2>🦺 Gönüllü & Saha İhbarı</h2>
    <span class="pill" id="regionBadge">Bağlanıyor...</span>
  </div>
  <div class="card">
    <h3>+ Komuta Merkezine Enkaz İhbarı Gönder</h3>
    <label>Konum / Cadde Seçin (Bölge Haritası)</label>
    <select id="locSelect"><option value="">— Cadde / Mahalle Seçin (İsteğe Bağlı) —</option></select>
    <label>Ek Adres / Detay Notu (İsteğe Bağlı)</label>
    <input id="locName" placeholder="Örn: No:14, 3. kat, köşe bina...">
    <label>Enkaz / Hasar Durumu</label>
    <select id="damage"><option>Ağır</option><option>Çok Ağır / Yıkım</option><option>Orta</option><option>Hafif</option></select>
    <label>Tahmini Mahsur Kişi</label>
    <select id="trapped"><option>Orta (5-20)</option><option>Çok (20+)</option><option>Az (1-5)</option></select>
    <label>Ulaşım Durumu</label>
    <select id="access"><option>Kısmen Zor</option><option>Çok Zor / Dar</option><option>Açık</option></select>
    <label>Bina Durumu</label>
    <select id="building"><option>Eski / Riskli Bina</option><option>Orta Yaşlı</option><option>Yeni Bina</option></select>
    <label>Bu Hedefe Yönlendirilecek Ekipler</label>
    <div style="display:flex;flex-direction:column;gap:6px;padding:6px 2px;font-size:13px;">
      <label style="display:flex;align-items:center;gap:6px;margin:0;color:#F8FAFC;"><input type="checkbox" id="reqAK" checked style="width:auto;"> AFAD-AK (Arama-Kurtarma)</label>
      <label style="display:flex;align-items:center;gap:6px;margin:0;color:#F8FAFC;"><input type="checkbox" id="reqUMKE" checked style="width:auto;"> UMKE (Sağlık)</label>
      <label style="display:flex;align-items:center;gap:6px;margin:0;color:#F8FAFC;"><input type="checkbox" id="reqITF" checked style="width:auto;"> İTFAİYE (Ağır Araç / Yangın)</label>
    </div>
    <button onclick="sendReport()">🚨 Komuta Merkezine İhbarı İlet</button>
    <div class="toast" id="toast"></div>
  </div>
  <div class="card" style="border-color:#7F1D1D;">
    <h3 style="color:#FCA5A5;">🚧 Kapalı Yol / Çökme Bildir</h3>
    <label>Kapalı Cadde / Sokak Seçin</label>
    <select id="roadLocSelect"><option value="">— Kapalı Cadde / Sokak Seçin —</option></select>
    <label>Kısa Not (İsteğe Bağlı)</label>
    <input id="roadNote" placeholder="Örn: Enkaz nedeniyle kapalı">
    <button class="b-road" onclick="sendRoadReport()">🚧 Yolu Kapalı Olarak Bildir</button>
    <div class="toast" id="roadToast"></div>
  </div>
  <div class="card">
    <h3>🏕 Güvenli Toplanma Alanları</h3>
    <ul id="safeList"><li>Yükleniyor...</li></ul>
  </div>
  <div class="card">
    <h3>📋 Aktif Öncelikli İhbarlar</h3>
    <ul id="incList"><li>Henüz aktif ihbar yok.</li></ul>
  </div>
  <a class="back" href="/">← Rol Seçimine Dön</a>
</div>
<script>
let regionLocations = [];
let lastRegionKey = '';

function escHtml(s) {
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

async function poll() {
  try {
    const r = await fetch('/api/state');
    const st = await r.json();
    document.getElementById('regionBadge').textContent = st.region_display || 'LAN';
    const locs = st.locations || [];
    const rKey = st.region || '';
    if (rKey !== lastRegionKey || regionLocations.length !== locs.length) {
      lastRegionKey = rKey;
      regionLocations = locs;
      const sel = document.getElementById('locSelect');
      const prev = sel.value;
      const opts = locs.map((l, idx) => `<option value="${idx}">${escHtml(l.name)}</option>`).join('');
      sel.innerHTML = '<option value="">— Cadde / Mahalle Seçin (İsteğe Bağlı) —</option>' + opts;
      if (prev && Number(prev) < locs.length) sel.value = prev;

      const rsel = document.getElementById('roadLocSelect');
      const rprev = rsel.value;
      rsel.innerHTML = '<option value="">— Kapalı Cadde / Sokak Seçin —</option>' + opts;
      if (rprev && Number(rprev) < locs.length) rsel.value = rprev;
    }
    const sz = st.safe_zones || [];
    document.getElementById('safeList').innerHTML = sz.length ? sz.map(z => `<li>${escHtml(z.name)}</li>`).join('') : '<li>Kayıt yok</li>';
    const incs = st.incidents || [];
    document.getElementById('incList').innerHTML = incs.length
      ? incs.map(i => `<li><strong>HEDEF ${Number(i.hedef_no)}</strong> — ${escHtml(i.mahalle_adi)} (${escHtml(i.ml_sinifi)})</li>`).join('')
      : '<li>Henüz aktif ihbar yok.</li>';
  } catch (e) {}
}
async function sendReport() {
  const reqTeams = [];
  if (document.getElementById('reqAK').checked) reqTeams.push('Arama-Kurtarma');
  if (document.getElementById('reqUMKE').checked) reqTeams.push('Sağlık (UMKE)');
  if (document.getElementById('reqITF').checked) reqTeams.push('İtfaiye / Ağır Araç');
  const selIdx = document.getElementById('locSelect').value;
  const chosenLoc = selIdx !== '' ? regionLocations[Number(selIdx)] : null;
  const customNote = document.getElementById('locName').value.trim();
  const payload = {
    selected_location: chosenLoc ? chosenLoc.name : '',
    lat: chosenLoc ? chosenLoc.lat : null,
    lon: chosenLoc ? chosenLoc.lon : null,
    mahalle_adi: customNote || (chosenLoc ? chosenLoc.name : 'Gönüllü Saha İhbarı'),
    hasar_durumu_lbl: document.getElementById('damage').value,
    mahsur_kisi_lbl: document.getElementById('trapped').value,
    ulasim_durumu_lbl: document.getElementById('access').value,
    bina_durumu_lbl: document.getElementById('building').value,
    gerekli_ekipler: reqTeams.length ? reqTeams : ['Arama-Kurtarma'],
  };
  await fetch('/api/report', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload) });
  document.getElementById('locName').value = '';
  document.getElementById('locSelect').value = '';
  document.getElementById('toast').textContent = '✓ İhbar Komuta Merkezine iletildi ve haritada işaretlendi!';
  setTimeout(poll, 450);
}
async function sendRoadReport() {
  const selIdx = document.getElementById('roadLocSelect').value;
  const chosenLoc = selIdx !== '' ? regionLocations[Number(selIdx)] : null;
  const note = document.getElementById('roadNote').value.trim();
  if (!chosenLoc && !note) {
    document.getElementById('roadToast').textContent = 'Lütfen kapalı cadde seçin veya kısa not girin.';
    return;
  }
  const payload = {
    selected_location: chosenLoc ? chosenLoc.name : note,
    lat: chosenLoc ? chosenLoc.lat : null,
    lon: chosenLoc ? chosenLoc.lon : null,
    note,
  };
  await fetch('/api/report_road', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload) });
  document.getElementById('roadNote').value = '';
  document.getElementById('roadLocSelect').value = '';
  document.getElementById('roadToast').textContent = '✓ Kapalı yol bildirimi Komuta Merkezine iletildi ve rotalar güncellendi!';
  setTimeout(poll, 450);
}
poll();
setInterval(poll, 3000);
</script>
</body>
</html>
"""


class LanCommandServer:
    """Komuta Merkezi ile aynı yerel Wi-Fi/Hotspot üzerindeki cihazları internetsiz bağlar."""

    def __init__(
        self,
        get_state_fn: Callable[[], Dict[str, Any]],
        on_action_fn: Callable[[Dict[str, Any]], None],
        port: int = 8080,
        team_pin: str = DEFAULT_TEAM_PIN,
    ) -> None:
        self._get_state = get_state_fn
        self._on_action = on_action_fn
        self.port = port
        self.team_pin = str(team_pin)
        self.host_ip = get_local_ip()
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def is_running(self) -> bool:
        return self._httpd is not None

    def start(self) -> int:
        if self._httpd is not None:
            return self.port

        get_state = self._get_state
        on_action = self._on_action
        expected_pin = self.team_pin

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return  # Sessiz çalışma (konsol spam'i yok)

            def _send_bytes(self, body: bytes, content_type: str, code: int = 200) -> None:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                path = self.path.split("?")[0]
                if path == "/":
                    self._send_bytes(LANDING_HTML.encode("utf-8"), "text/html; charset=utf-8")
                elif path == "/ekip":
                    self._send_bytes(EKIP_HTML.encode("utf-8"), "text/html; charset=utf-8")
                elif path == "/gonullu":
                    self._send_bytes(GONULLU_HTML.encode("utf-8"), "text/html; charset=utf-8")
                elif path == "/api/state":
                    data = json.dumps(get_state(), ensure_ascii=False).encode("utf-8")
                    self._send_bytes(data, "application/json; charset=utf-8")
                else:
                    self._send_bytes(b"Not Found", "text/plain; charset=utf-8", 404)

            def do_POST(self) -> None:
                path = self.path.split("?")[0]
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception:
                    self._send_bytes(b'{"ok":false}', "application/json", 400)
                    return

                if path == "/api/verify_pin":
                    provided = str(payload.get("pin", "")).strip()
                    if provided == expected_pin:
                        self._send_bytes(b'{"ok":true}', "application/json; charset=utf-8", 200)
                    else:
                        err_body = json.dumps(
                            {
                                "ok": False,
                                "error": "Hatalı PIN — Yalnızca yetkili saha ekipleri erişebilir",
                            },
                            ensure_ascii=False,
                        ).encode("utf-8")
                        self._send_bytes(err_body, "application/json; charset=utf-8", 403)
                    return

                if path in {"/api/team_status", "/api/complete_task"}:
                    provided = str(
                        payload.get("pin") or self.headers.get("X-Team-Pin") or ""
                    ).strip()
                    if provided != expected_pin:
                        err_body = json.dumps(
                            {"ok": False, "error": "Yetkisiz istek: Geçersiz ekip PIN'i"},
                            ensure_ascii=False,
                        ).encode("utf-8")
                        self._send_bytes(err_body, "application/json; charset=utf-8", 403)
                        return
                    cur_state = get_state()
                    team_name = str(payload.get("team", ""))
                    if (cur_state.get("teams") or {}).get(team_name) is None:
                        err_body = json.dumps(
                            {
                                "ok": False,
                                "error": "Ekibiniz henüz Komuta Merkezi tarafından haritada konumlandırılmadı.",
                            },
                            ensure_ascii=False,
                        ).encode("utf-8")
                        self._send_bytes(err_body, "application/json; charset=utf-8", 409)
                        return
                    if path == "/api/team_status":
                        status_val = str(payload.get("status", "")).strip()
                        if status_val not in VALID_TEAM_STATUSES:
                            err_body = json.dumps(
                                {"ok": False, "error": f"Geçersiz ekip durumu: {status_val}"},
                                ensure_ascii=False,
                            ).encode("utf-8")
                            self._send_bytes(err_body, "application/json; charset=utf-8", 400)
                            return
                        on_action({"type": "team_status", **payload})
                    else:
                        on_action({"type": "complete_task", **payload})
                elif path == "/api/report":
                    on_action({"type": "add_report", **payload})
                elif path == "/api/report_road":
                    on_action({"type": "report_road", **payload})
                else:
                    self._send_bytes(b'{"ok":false}', "application/json", 404)
                    return

                self._send_bytes(b'{"ok":true}', "application/json; charset=utf-8")

        for cand_port in range(self.port, self.port + 15):
            try:
                httpd = ThreadingHTTPServer(("0.0.0.0", cand_port), _Handler)
                self.port = cand_port
                self._httpd = httpd
                break
            except OSError:
                continue

        if self._httpd is None:
            raise RuntimeError("Yerel ağ sunucusu için boş port bulunamadı.")

        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
            self._thread = None
