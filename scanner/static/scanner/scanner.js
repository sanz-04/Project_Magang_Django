(function () {
  "use strict";
  var app = document.getElementById("app");
  var cfg = {
    scanUrl: app.dataset.scanUrl,
    gate: app.dataset.gate,
    autoHideMs: parseInt(app.dataset.autoHideMs || "2500", 10),   // layar hijau menutup sendiri agar antrean cepat
    sameCodeIgnoreMs: 3000,                                         // abaikan QR yang sama yang masih dipegang di depan kamera
    timeoutMs: parseInt(app.dataset.timeoutMs || "8000", 10)
  };
  var csrf = app.querySelector("[name=csrfmiddlewaretoken]").value;
  var $ = function (id) { return document.getElementById(id); };
  var overlay = $("overlay"), reader = $("reader"), camError = $("cam-error");
  var scanner = null, busy = false, lastText = "", lastDismissAt = 0, hideTimer = null, audioCtx = null;

  /* ---------- suara dan getar ---------- */
  function ensureAudio() {
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!audioCtx && AC) { audioCtx = new AC(); }
    if (audioCtx && audioCtx.state === "suspended") { audioCtx.resume(); }
  }
  function tone(freq, at, dur, type) {
    if (!audioCtx) { return; }
    var o = audioCtx.createOscillator(), g = audioCtx.createGain();
    o.type = type; o.frequency.value = freq; g.gain.value = 0.3;
    o.connect(g); g.connect(audioCtx.destination);
    var t = audioCtx.currentTime + at; o.start(t); o.stop(t + dur);
  }
  var SOUND = {               // pola berbeda agar petugas tahu hasilnya tanpa melihat layar
    success: [[880, 0, 0.18, "sine"]],
    already_used: [[600, 0, 0.12, "square"], [600, 0.22, 0.12, "square"]],
    invalid: [[220, 0, 0.6, "sawtooth"]],
    expired: [[220, 0, 0.6, "sawtooth"]],
    error: [[220, 0, 0.6, "sawtooth"]]
  };
  var VIBRATE = { success: [80], already_used: [70, 70, 70], invalid: [500], expired: [500], error: [500] };
  function feedback(kind) {
    (SOUND[kind] || SOUND.error).forEach(function (n) { tone(n[0], n[1], n[2], n[3]); });
    if (navigator.vibrate) { navigator.vibrate(VIBRATE[kind] || VIBRATE.error); }
  }

  /* ---------- layar hasil ---------- */
  function clearNode(n) { while (n.firstChild) { n.removeChild(n.firstChild); } }
  function addDetail(label, value) {
    if (!value) { return; }
    var dl = $("ov-details"), dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = label; dd.textContent = value;     // textContent: data peserta tidak pernah dianggap HTML
    dl.appendChild(dt); dl.appendChild(dd);
  }
  function show(kind, data) {
    clearTimeout(hideTimer);
    var cls = { success: "res-success", already_used: "res-already", invalid: "res-invalid", expired: "res-expired" }[kind] || "res-error";
    overlay.className = "overlay " + cls;
    $("ov-headline").textContent = data.headline || data.message || "";
    $("ov-message").textContent = data.headline ? (data.message || "") : "";
    clearNode($("ov-details"));
    var p = data.participant;
    $("ov-badge").hidden = !(p && p.is_representative);
    $("ov-name").textContent = p ? p.name : "";
    if (p) {
      addDetail("Pangkat", p.rank);
      if (p.is_representative) {
        addDetail("Jabatan wakil", p.position);
        addDetail("Mewakili jabatan", p.represents);
      } else {
        addDetail("Jabatan", p.position);
      }
      addDetail("UO", p.unit_org);
      addDetail("Matra", p.matra);
      addDetail("Kode", p.registration_code);
    }
    var t = "";
    if (kind === "success" && data.attended_at) { t = "Tercatat " + data.attended_at + (data.first_gate ? " · " + data.first_gate : ""); }
    if (kind === "already_used" && data.attended_at) { t = "Dipakai pada " + data.attended_at + (data.first_gate ? " · " + data.first_gate : ""); }
    $("ov-time").textContent = t;
    overlay.hidden = false;
    feedback(kind);
    if (kind === "success") { hideTimer = setTimeout(dismiss, cfg.autoHideMs); }   // kuning dan merah menunggu petugas
  }
  function dismiss() {
    clearTimeout(hideTimer);
    overlay.hidden = true;
    lastDismissAt = Date.now();
    busy = false;
    if (scanner) { try { scanner.resume(); } catch (e) { /* kamera belum aktif */ } }
  }

  /* ---------- statistik dan riwayat ---------- */
  function updateStats(s) {
    if (!s || s.attended === undefined) { return; }
    $("stat-attended").textContent = s.attended;
    $("stat-expected").textContent = s.expected;
  }
  function addRecent(kind, data) {
    var ul = $("recent"), li = document.createElement("li"), now = new Date();
    var hh = ("0" + now.getHours()).slice(-2) + ":" + ("0" + now.getMinutes()).slice(-2) + ":" + ("0" + now.getSeconds()).slice(-2);
    var label = { success: "DITERIMA", already_used: "SUDAH DIPAKAI", invalid: "TIDAK VALID", expired: "KEDALUWARSA" }[kind] || "GALAT";
    li.className = "r-" + (kind === "already_used" ? "already" : kind);
    var who = data.participant ? data.participant.name : "-";
    li.textContent = hh + " · " + label + " · " + who;
    var empty = ul.querySelector(".r-none");
    if (empty) { ul.removeChild(empty); }
    ul.insertBefore(li, ul.firstChild);
    while (ul.children.length > 6) { ul.removeChild(ul.lastChild); }
  }

  /* ---------- kirim ke server ---------- */
  function send(text) {
    var ctrl = window.AbortController ? new AbortController() : null;
    var timer = setTimeout(function () { if (ctrl) { ctrl.abort(); } }, cfg.timeoutMs);
    return fetch(cfg.scanUrl, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify({ token: text, gate: cfg.gate }),
      signal: ctrl ? ctrl.signal : undefined
    }).then(function (r) {
      clearTimeout(timer);
      // Isi bukan JSON (mis. halaman galat server) tetap dilaporkan sebagai galat server, bukan "tidak ada koneksi"
      return r.json().catch(function () { return {}; }).then(function (data) { return { status: r.status, data: data }; });
    }, function (err) { clearTimeout(timer); throw err; });
  }

  function onScan(text) {
    if (busy) { return; }
    if (text === lastText && Date.now() - lastDismissAt < cfg.sameCodeIgnoreMs) { return; }
    busy = true; lastText = text;
    try { scanner.pause(true); } catch (e) { /* abaikan */ }
    send(text).then(function (res) {
      var d = res.data || {};
      if (res.status === 401 || res.status === 403) {
        lastText = "";                                  // galat: scan ulang QR yang sama harus langsung diterima
        show("error", { headline: "SESI BERAKHIR", message: d.message || "Login ulang untuk melanjutkan.", participant: null });
        addRecent("error", {});
        return;
      }
      if (res.status !== 200) {
        lastText = "";
        show("error", { headline: "SCAN TIDAK DIPROSES", message: d.message || "Terjadi kesalahan di server. Scan ulang.", participant: null });
        addRecent("error", {});
        return;
      }
      updateStats(d.stats);
      addRecent(d.result, d);
      show(d.result, d);
    }).catch(function () {
      // Jaringan putus: scan BELUM tercatat. Beri tahu jelas agar petugas mengulang, bukan mengira berhasil.
      lastText = "";
      show("error", { headline: "TIDAK ADA KONEKSI", message: "Scan belum tercatat. Periksa jaringan lalu pindai ulang QR yang sama.", participant: null });
      addRecent("error", {});
    });
  }

  /* ---------- kamera ---------- */
  function startCamera() {
    ensureAudio();                                   // browser menuntut sentuhan pengguna sebelum suara boleh diputar
    $("btn-start").hidden = true;
    reader.hidden = false; camError.hidden = true;
    scanner = new Html5Qrcode("reader", {
      formatsToSupport: [Html5QrcodeSupportedFormats.QR_CODE],
      experimentalFeatures: { useBarCodeDetectorIfSupported: true },   // pemindai bawaan Chrome Android bila ada
      verbose: false
    });
    var box = function (w, h) { var m = Math.floor(Math.min(w, h) * 0.85); return { width: m, height: m }; };
    scanner.start(
      { facingMode: "environment" },
      { fps: 10, qrbox: box,
        videoConstraints: { facingMode: "environment", width: { ideal: 1280 }, height: { ideal: 720 } } },   // resolusi tinggi = modul QR lebih jelas
      onScan,
      function () { /* galat per-frame (QR belum terbaca) sengaja diabaikan */ }
    ).catch(function (err) {
      reader.hidden = true; $("btn-start").hidden = false;
      camError.textContent = "Kamera tidak dapat dibuka. Izinkan akses kamera di browser. Catatan: kamera hanya berfungsi lewat HTTPS atau alamat localhost. (" + err + ")";
      camError.hidden = false;
    });
    if (navigator.wakeLock && navigator.wakeLock.request) { navigator.wakeLock.request("screen").catch(function () {}); }
  }

  $("btn-start").addEventListener("click", startCamera);
  $("ov-next").addEventListener("click", dismiss);
  window.addEventListener("pagehide", function () { if (scanner) { try { scanner.stop(); } catch (e) { /* abaikan */ } } });
})();