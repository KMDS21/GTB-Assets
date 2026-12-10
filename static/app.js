/* GTB Steel Asset Management — small progressive enhancements. */
(function () {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /* Sidebar toggle (desktop collapse + mobile drawer). */
  const sidebarToggle = $("[data-sidebar-toggle]");
  const isMobile = () => window.innerWidth <= 960;

  function setSidebar(open) {
    document.body.classList.toggle("sidebar-open", open);
    if (sidebarToggle) sidebarToggle.setAttribute("aria-expanded", open ? "true" : "false");
  }

  try {
    if (!isMobile() && localStorage.getItem("gtb_sidebar") === "collapsed") {
      document.body.classList.add("sidebar-collapsed");
      if (sidebarToggle) sidebarToggle.setAttribute("aria-expanded", "false");
    }
  } catch (e) {}

  if (sidebarToggle) {
    sidebarToggle.addEventListener("click", () => {
      if (isMobile()) {
        setSidebar(!document.body.classList.contains("sidebar-open"));
      } else {
        const collapsed = document.body.classList.toggle("sidebar-collapsed");
        sidebarToggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
        try { localStorage.setItem("gtb_sidebar", collapsed ? "collapsed" : "open"); } catch (e) {}
      }
    });
  }
  $$("[data-sidebar-close]").forEach((element) => {
    element.addEventListener("click", () => setSidebar(false));
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") setSidebar(false);
  });
  window.addEventListener("resize", () => {
    if (!isMobile()) setSidebar(false);
  });
  $$(".side-link").forEach((link) => {
    link.addEventListener("click", () => {
      if (isMobile()) setSidebar(false);
    });
  });

  function refreshSelection(form) {
    const boxes = $$('input[name="ids"]', form);
    if (!boxes.length) return;
    const selected = boxes.filter((box) => box.checked).length;
    const master = $("[data-select-all]", form);
    if (master) {
      master.checked = selected > 0 && selected === boxes.length;
      master.indeterminate = selected > 0 && selected < boxes.length;
    }
    $$("[data-selected-count]", form).forEach((badge) => {
      badge.textContent = selected ? String(selected) : "";
      badge.hidden = selected === 0;
    });
  }

  function refreshAllSelections() {
    $$("form").forEach((form) => {
      if ($('input[name="ids"]', form)) refreshSelection(form);
    });
  }

  document.addEventListener("change", (event) => {
    const target = event.target;

    if (target.matches("[data-select-all]")) {
      const form = target.closest("form");
      $$('input[name="ids"]', form).forEach((box) => {
        box.checked = target.checked;
      });
    }

    if (target.matches('input[name="ids"]')) {
      refreshSelection(target.closest("form"));
    }

    if (target.matches("[data-file-input]")) {
      const label = target.closest(".file-drop");
      const nameEl = label ? $("[data-file-name]", label) : null;
      if (nameEl) {
        nameEl.textContent = target.files && target.files.length
          ? target.files[0].name
          : "No file selected";
      }
    }
  });

  document.addEventListener("input", (event) => {
    const form = event.target.closest("form[data-confirm-tag]");
    if (!form) return;
    const expected = (form.dataset.confirmTag || "").trim().toUpperCase();
    const value = (event.target.value || "").trim().toUpperCase();
    const button = $("[data-confirm-submit]", form);
    if (button) button.disabled = value !== expected;
  });

  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
      event.preventDefault();
    }
  });

  $$(".file-drop").forEach((label) => {
    ["dragenter", "dragover"].forEach((type) => {
      label.addEventListener(type, () => label.classList.add("is-dragging"));
    });
    ["dragleave", "drop"].forEach((type) => {
      label.addEventListener(type, () => label.classList.remove("is-dragging"));
    });
  });

  refreshAllSelections();

  /* Theme toggle (light / dark). */
  const themeToggle = $("[data-theme-toggle]");
  function syncThemeIcons() {
    if (!themeToggle) return;
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    const lightIcon = $(".theme-icon-light", themeToggle);
    const darkIcon = $(".theme-icon-dark", themeToggle);
    if (lightIcon) lightIcon.hidden = isDark;
    if (darkIcon) darkIcon.hidden = !isDark;
    themeToggle.setAttribute("aria-pressed", isDark ? "true" : "false");
  }
  syncThemeIcons();
  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      if (next === "dark") {
        document.documentElement.setAttribute("data-theme", "dark");
      } else {
        document.documentElement.removeAttribute("data-theme");
      }
      try { localStorage.setItem("gtb_theme", next); } catch (e) {}
      syncThemeIcons();
    });
  }

  /* Global search shortcut (Ctrl+K / Cmd+K or /). */
  const globalSearch = $("[data-global-search]");
  if (globalSearch) {
    document.addEventListener("keydown", (event) => {
      const tag = (document.activeElement && document.activeElement.tagName) || "";
      const inField = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (document.activeElement && document.activeElement.isContentEditable);
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        globalSearch.focus();
        globalSearch.select();
      } else if (!inField && event.key === "/") {
        event.preventDefault();
        globalSearch.focus();
      }
    });
  }

  /* Dismissible flash alerts. */
  $$("[data-flash]").forEach((flash) => {
    const closeBtn = $("[data-flash-close]", flash);
    if (closeBtn) {
      closeBtn.addEventListener("click", () => flash.remove());
    }
    if (flash.classList.contains("flash-success") || flash.classList.contains("flash-info")) {
      window.setTimeout(() => {
        if (flash.parentNode) flash.remove();
      }, 6000);
    }
  });

  /* Password visibility toggle. */
  $$("[data-password-toggle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const wrap = btn.closest(".password-wrap");
      const input = wrap ? $("input", wrap) : null;
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      const eyeShow = $("[data-eye-show]", btn);
      const eyeHide = $("[data-eye-hide]", btn);
      if (eyeShow) eyeShow.hidden = show;
      if (eyeHide) eyeHide.hidden = !show;
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
    });
  });

  /* Live asset tag preview on registration form. */
  const tagPreview = $("[data-tag-preview]");
  const locSelect = $("#tag_location");
  const catSelect = $("#category");
  if (tagPreview && locSelect && catSelect) {
    const updateTagPreview = () => {
      const hoCode = tagPreview.dataset.ho || "";
      const itCode = tagPreview.dataset.it || "";
      const locPart = locSelect.value === hoCode ? "HO" : "FCTY";
      const catPart = catSelect.value === itCode ? "IT" : "GEN";
      tagPreview.textContent = `GTB-${locPart}-${catPart}-0001`;
    };
    locSelect.addEventListener("change", updateTagPreview);
    catSelect.addEventListener("change", updateTagPreview);
  }

  /* Auto-submit inventory filter dropdowns on change. */
  $$("form[data-auto-filter] select").forEach((select) => {
    select.addEventListener("change", () => {
      const form = select.closest("form");
      if (form) form.submit();
    });
  });
})();
