    (function () {
      try {
        var stored = localStorage.getItem("tni-theme");
        var isDark = stored === null ? true : stored === "dark";
        document.documentElement.classList.toggle("dark", isDark);
        document.documentElement.dataset.theme = isDark ? "dark" : "light";
      } catch (e) { /* penyimpanan diblokir */ }
    })();

    (function () {
      var ICONS = {
        accounts: "manage_accounts",
        auth: "verified_user",
        events: "event",
        invitations: "mail",
        registrations: "how_to_reg",
        scanner: "qr_code_scanner"
      };
      document.querySelectorAll("[data-app]").forEach(function (el) {
        el.textContent = ICONS[el.getAttribute("data-app")] || "apps";
      });
    })();

    (function () {
      var KEY = "tni-theme";
      var root = document.documentElement;
      var icon = document.getElementById("theme-icon");
      var iconMobile = document.getElementById("theme-icon-mobile");
      var label = document.getElementById("theme-label");

      function updateUI(isDark) {
        root.classList.toggle("dark", isDark);
        root.dataset.theme = isDark ? "dark" : "light";
        if (document.body) document.body.classList.toggle("dark", isDark);
        if (icon) icon.textContent = isDark ? "light_mode" : "dark_mode";
        if (iconMobile) iconMobile.textContent = isDark ? "light_mode" : "dark_mode";
        if (label) label.textContent = isDark ? "MODE TERANG" : "MODE GELAP";
        var mobileBtn = document.getElementById("theme-toggle-mobile");
        if (mobileBtn) mobileBtn.setAttribute("aria-label", isDark ? "Aktifkan mode terang" : "Aktifkan mode gelap");
      }

      var stored = null;
      try { stored = localStorage.getItem(KEY); } catch (e) { /* penyimpanan diblokir */ }
      updateUI(stored === null ? true : stored === "dark");

      function toggleTheme() {
        var isDark = !root.classList.contains("dark");
        updateUI(isDark);
        try {
          localStorage.setItem(KEY, isDark ? "dark" : "light");
          localStorage.setItem("theme", isDark ? "dark" : "light");
        } catch (e) { /* abaikan */ }
      }

      var toggle = document.getElementById("theme-toggle");
      var toggleMobile = document.getElementById("theme-toggle-mobile");
      if (toggle) toggle.addEventListener("click", toggleTheme);
      if (toggleMobile) toggleMobile.addEventListener("click", toggleTheme);
    })();

    (function () {
      var container = document.getElementById("profile-menu-container");
      var button = document.getElementById("profile-menu-button");
      var dropdown = document.getElementById("profile-dropdown");
      if (!container || !button || !dropdown) return;

      function closeMenu(returnFocus) {
        if (dropdown.hidden) return;
        dropdown.hidden = true;
        button.setAttribute("aria-expanded", "false");
        if (returnFocus) button.focus();
      }

      button.addEventListener("click", function (e) {
        e.stopPropagation();
        var willOpen = dropdown.hidden;
        dropdown.hidden = !willOpen;
        button.setAttribute("aria-expanded", String(willOpen));
        if (willOpen) {
          var first = dropdown.querySelector("a, button");
          if (first) first.focus();
        }
      });

      document.addEventListener("click", function (e) {
        if (!container.contains(e.target)) closeMenu(false);
      });

      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape") closeMenu(true);
      });
    })();

    (function () {
      var body = document.body;
      var sidebar = document.getElementById("sidebar");
      var toggle = document.getElementById("sidebar-toggle");
      var overlay = document.getElementById("sidebar-overlay");
      if (!sidebar || !toggle || !overlay) return;

      var desktopQuery = window.matchMedia("(min-width: 768px)");

      function isDesktop() { return desktopQuery.matches; }

      function setMobileOpen(open) {
        body.classList.toggle("sidebar-open", open);
        overlay.hidden = !open;
        toggle.setAttribute("aria-expanded", String(open));
        toggle.setAttribute("aria-label", open ? "Tutup navigasi" : "Buka navigasi");
      }

      function setDesktopCollapsed(collapsed) {
        body.classList.toggle("sidebar-collapsed", collapsed);
        toggle.setAttribute("aria-expanded", String(!collapsed));
        toggle.setAttribute("aria-label", collapsed ? "Buka navigasi" : "Tutup navigasi");
      }

      function syncForViewport() {
        body.classList.remove("sidebar-open", "sidebar-collapsed");
        overlay.hidden = true;
        if (isDesktop()) {
          toggle.setAttribute("aria-expanded", "true");
          toggle.setAttribute("aria-label", "Tutup navigasi");
        } else {
          toggle.setAttribute("aria-expanded", "false");
          toggle.setAttribute("aria-label", "Buka navigasi");
        }
      }

      toggle.addEventListener("click", function () {
        if (isDesktop()) {
          setDesktopCollapsed(!body.classList.contains("sidebar-collapsed"));
        } else {
          setMobileOpen(!body.classList.contains("sidebar-open"));
        }
      });

      overlay.addEventListener("click", function () {
        setMobileOpen(false);
        toggle.focus();
      });

      sidebar.querySelectorAll(".nav-group-toggle").forEach(function (button) {
        button.addEventListener("click", function () {
          var panel = document.getElementById(button.getAttribute("aria-controls"));
          if (!panel) return;
          var willOpen;
          if (isDesktop() && body.classList.contains("sidebar-collapsed")) {
            setDesktopCollapsed(false);
            willOpen = true;
          } else {
            willOpen = button.getAttribute("aria-expanded") !== "true";
          }
          button.setAttribute("aria-expanded", String(willOpen));
          panel.hidden = !willOpen;
          var group = button.closest(".nav-group");
          if (group) group.classList.toggle("is-open", willOpen);
        });
      });

      sidebar.addEventListener("click", function (e) {
        if (!isDesktop() && e.target.closest("a")) setMobileOpen(false);
      });

      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && body.classList.contains("sidebar-open")) {
          setMobileOpen(false);
          toggle.focus();
        }
      });

      if (desktopQuery.addEventListener) {
        desktopQuery.addEventListener("change", syncForViewport);
      } else if (desktopQuery.addListener) {
        desktopQuery.addListener(syncForViewport);
      }
      syncForViewport();
    })();