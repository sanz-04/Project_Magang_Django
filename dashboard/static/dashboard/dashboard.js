(function () {
  "use strict";
  var box = document.getElementById("summary");
  var statusEl = document.getElementById("poll-status");

  /* ---------- pembaruan otomatis ringkasan (hanya angka agregat) ---------- */
  if (box) {
    var interval = parseInt(box.dataset.interval || "8000", 10), failing = false;
    var tick = function () {
      if (document.hidden) { return; }                                    // tab tidak terlihat: hemat server
      fetch(box.dataset.url, { credentials: "same-origin", cache: "no-store", headers: { "X-Requested-With": "fetch" } })
        .then(function (r) {
          if (r.status === 401 || r.status === 403) {
            if (statusEl) { statusEl.textContent = "Sesi berakhir. Muat ulang halaman dan masuk kembali."; }
            clearInterval(timer); return null;
          }
          if (!r.ok) { throw new Error("status " + r.status); }
          return r.text();
        })
        .then(function (html) {
          if (html === null) { return; }
          box.innerHTML = html; failing = false;                          // html berasal dari server dan sudah di-escape oleh template
          if (statusEl) { statusEl.textContent = "Diperbarui otomatis setiap " + Math.round(interval / 1000) + " detik."; }
        })
        .catch(function () {
          failing = true;
          if (statusEl) { statusEl.textContent = "Gagal memperbarui. Mencoba lagi... (angka di layar mungkin belum terbaru)"; }
        });
    };
    var timer = setInterval(tick, interval);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) { tick(); } });
  }

  /* ---------- alasan absen manual: satu pilihan di atas berlaku untuk semua tombol ---------- */
  var reason = document.getElementById("reason-select");
  if (reason) {
    var sync = function () {
      Array.prototype.forEach.call(document.querySelectorAll("input[name=reason]"), function (i) { i.value = reason.value; });
    };
    reason.addEventListener("change", sync); sync();
  }

  /* ---------- konfirmasi sebelum menandai/membatalkan (teks dari atribut data, bukan HTML) ---------- */
  Array.prototype.forEach.call(document.querySelectorAll("form.js-confirm"), function (f) {
    f.addEventListener("submit", function (e) { if (!window.confirm(f.dataset.confirm)) { e.preventDefault(); } });
  });
})();