/* ============================================================
   RP Huye · Promotion Decision Support
   Client-side helpers — CSP-safe (no inline JS/eval)
   ============================================================ */

(function () {
  "use strict";

  /* ── 1. Score bars ──────────────────────────────────────── */
  function initScoreBars() {
    document.querySelectorAll("span.bar[data-w]").forEach(function (b) {
      b.style.width = b.getAttribute("data-w") + "%";
    });
  }

  /* ── 2. Live CAT+SA final mark calculation ──────────────── */
  function initMarkCalc() {
    document.querySelectorAll("tr[data-enr]").forEach(function (tr) {
      var cat = tr.querySelector("input.cat");
      var sa  = tr.querySelector("input.sa");
      var out = tr.querySelector(".final");
      if (!cat || !sa || !out) return;
      function upd() {
        var c = parseFloat(cat.value), s = parseFloat(sa.value);
        cat.setCustomValidity(
          cat.value !== "" && (isNaN(c) || c < 0 || c > 40) ? "CAT must be 0-40" : ""
        );
        sa.setCustomValidity(
          sa.value !== "" && (isNaN(s) || s < 0 || s > 60) ? "SA must be 0-60" : ""
        );
        out.textContent =
          (!isNaN(c) && !isNaN(s) && !cat.validationMessage && !sa.validationMessage)
            ? (c + s).toFixed(2) : "\u2014";
      }
      cat.addEventListener("input", upd);
      sa.addEventListener("input", upd);
      upd();
    });
  }

  /* ── 3. Select-all checkboxes ───────────────────────────── */
  function initSelectAll() {
    document.querySelectorAll("input[data-select-all]").forEach(function (box) {
      box.addEventListener("change", function () {
        document.querySelectorAll(box.getAttribute("data-select-all")).forEach(function (c) {
          if (!c.disabled) c.checked = box.checked;
        });
      });
    });
  }

  /* ── 4. Auto-dismiss flash alerts ──────────────────────── */
  function initFlashAlerts() {
    document.querySelectorAll(".flash").forEach(function (el) {
      var closeBtn = document.createElement("button");
      closeBtn.className = "flash-close";
      closeBtn.setAttribute("aria-label", "Dismiss");
      closeBtn.textContent = "\u00D7";
      closeBtn.addEventListener("click", function () { dismissFlash(el); });
      el.appendChild(closeBtn);

      var bar = document.createElement("div");
      bar.className = "flash-progress";
      el.appendChild(bar);

      var delay = el.classList.contains("success") ? 6000
                : el.classList.contains("warning") ? 8000
                : 0;
      if (delay > 0) {
        bar.style.animationDuration = (delay / 1000) + "s";
        bar.classList.add("flash-progress-run");
        setTimeout(function () { dismissFlash(el); }, delay);
      }
    });
  }

  function dismissFlash(el) {
    el.classList.add("flash-hiding");
    setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 350);
  }

  /* ── 5. Custom confirmation modal ──────────────────────── */
  /*
   * HOW IT WORKS (reliable approach, no submit interception):
   *
   * In the HTML template the submit button uses:
   *   <button type="button" data-confirm="Message" data-form="form-id">Label</button>
   *
   * OR the form uses:
   *   <form data-confirm="Message">
   *
   * When the modal "Confirm" button is clicked we simply call
   * nativeFormSubmit(form) which uses HTMLFormElement.requestSubmit()
   * (or a fallback) so HTML5 validation runs normally.
   */

  var _modal    = null;
  var _callback = null;   /* function to call on confirmation */

  function buildModal() {
    if (_modal) return;
    var overlay = document.createElement("div");
    overlay.id = "confirm-overlay";
    overlay.className = "cm-overlay";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-labelledby", "cm-title");
    overlay.innerHTML =
      '<div class="cm-box">' +
        '<div class="cm-icon-wrap" id="cm-icon-wrap">' +
          '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">' +
            '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>' +
            '<line x1="12" y1="9" x2="12" y2="13"/>' +
            '<line x1="12" y1="17" x2="12.01" y2="17"/>' +
          '</svg>' +
        '</div>' +
        '<h2 class="cm-title" id="cm-title">Confirm action</h2>' +
        '<p class="cm-msg"  id="cm-msg"></p>' +
        '<div class="cm-actions">' +
          '<button class="cm-btn-cancel"  id="cm-cancel">Cancel</button>' +
          '<button class="cm-btn-confirm" id="cm-confirm">Confirm</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(overlay);
    _modal = overlay;

    document.getElementById("cm-cancel").addEventListener("click", closeModal);
    document.getElementById("cm-confirm").addEventListener("click", function () {
      var cb = _callback;
      closeModal();
      if (cb) cb();
    });
    overlay.addEventListener("click", function (e) {
      if (e.target === overlay) closeModal();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && overlay.classList.contains("cm-open")) closeModal();
    });
  }

  function openModal(message, onConfirm) {
    buildModal();
    _callback = onConfirm;
    document.getElementById("cm-msg").textContent = message;

    var wrap = document.getElementById("cm-icon-wrap");
    var btn  = document.getElementById("cm-confirm");

    if (/deactivate|delete|remove/i.test(message)) {
      wrap.className = "cm-icon-wrap cm-icon-danger";
      btn.className  = "cm-btn-confirm cm-btn-danger";
      btn.textContent = "Yes, proceed";
    } else if (/publish|approve/i.test(message)) {
      wrap.className = "cm-icon-wrap cm-icon-ok";
      btn.className  = "cm-btn-confirm cm-btn-ok";
      btn.textContent = "Approve & Publish";
    } else {
      wrap.className = "cm-icon-wrap cm-icon-warn";
      btn.className  = "cm-btn-confirm";
      btn.textContent = "Confirm";
    }

    _modal.classList.add("cm-open");
    document.getElementById("cm-confirm").focus();
  }

  function closeModal() {
    if (_modal) _modal.classList.remove("cm-open");
    _callback = null;
  }

  /* Submit a form properly — runs HTML5 validation, includes all field values */
  function safeSubmit(form) {
    if (typeof form.requestSubmit === "function") {
      /* Modern browsers: runs validation + submits with the form's first submit button */
      form.requestSubmit();
    } else {
      /* Fallback for older browsers */
      var dummy = document.createElement("input");
      dummy.type = "submit";
      dummy.className = "cm-submit-proxy";
      form.appendChild(dummy);
      dummy.click();
      form.removeChild(dummy);
    }
  }

  /* Attach confirm modal to:
     (a) <form data-confirm="...">  — intercepts the submit event
     (b) <button type="button" data-confirm="..." data-target-form="form-id">
         — button that shows modal then submits the named form               */
  function initConfirm() {

    /* (a) Forms with data-confirm */
    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
      var confirmed = false;
      form.addEventListener("submit", function (e) {
        if (confirmed) { confirmed = false; return; }   /* already confirmed → let it go */
        e.preventDefault();
        openModal(form.getAttribute("data-confirm"), function () {
          confirmed = true;
          safeSubmit(form);
        });
      });
    });

    /* (b) Standalone confirm buttons (type=button) */
    document.querySelectorAll("button[data-confirm]").forEach(function (btn) {
      var formId = btn.getAttribute("data-target-form");
      var form   = formId ? document.getElementById(formId)
                          : btn.closest("form");
      if (!form) return;
      var confirmed = false;
      btn.addEventListener("click", function () {
        openModal(btn.getAttribute("data-confirm"), function () {
          confirmed = true;
          safeSubmit(form);
        });
      });
    });
  }

  /* ── 6. Active nav link ─────────────────────────────────── */
  function initActiveNav() {
    var path = window.location.pathname;
    document.querySelectorAll(".nav-link").forEach(function (a) {
      if (a.getAttribute("href") === path) a.classList.add("active");
    });
  }

  /* ── 7. Mobile sidebar toggle ───────────────────────────── */
  function initSidebarToggle() {
    var toggle   = document.getElementById("sidebar-toggle");
    var sidebar  = document.getElementById("sidebar");
    var backdrop = document.getElementById("sidebar-backdrop");
    if (!toggle || !sidebar) return;

    function open() {
      sidebar.classList.add("sidebar-open");
      if (backdrop) backdrop.classList.add("active");
      toggle.setAttribute("aria-expanded", "true");
      document.body.style.overflow = "hidden";
    }
    function close() {
      sidebar.classList.remove("sidebar-open");
      if (backdrop) backdrop.classList.remove("active");
      toggle.setAttribute("aria-expanded", "false");
      document.body.style.overflow = "";
    }

    toggle.addEventListener("click", function () {
      sidebar.classList.contains("sidebar-open") ? close() : open();
    });
    if (backdrop) backdrop.addEventListener("click", close);

    /* Close on nav link click (mobile UX) */
    sidebar.querySelectorAll(".nav-link").forEach(function (a) {
      a.addEventListener("click", function () {
        if (window.innerWidth <= 900) close();
      });
    });

    /* Close on Escape */
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && sidebar.classList.contains("sidebar-open")) close();
    });
  }

  /* ── Init ───────────────────────────────────────────────── */
  document.addEventListener("DOMContentLoaded", function () {
    initScoreBars();
    initMarkCalc();
    initSelectAll();
    initFlashAlerts();
    initConfirm();
    initActiveNav();
    initSidebarToggle();
  });

})();
