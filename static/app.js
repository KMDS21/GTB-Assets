/* GTB Steel Asset Management — small progressive enhancements. */
(function () {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /* Navigation: docked on the page for desktop, slide-in drawer on phones.
     On desktop the panel can be collapsed and reopened from its edge tab. */
  const sidebarToggle = $("[data-sidebar-toggle]");
  const sidebarEl = $("#sidebar");
  const navCollapseBtn = $("[data-nav-collapse]");
  const navOpenBtn = $("[data-nav-open]");
  const desktopNav = window.matchMedia("(min-width: 64rem)");
  const isDesktopNav = () => desktopNav.matches;
  const navIsCollapsed = () => document.documentElement.classList.contains("nav-collapsed");

  function setPanelInert(hidden) {
    if (!sidebarEl) return;
    sidebarEl.inert = hidden;
    sidebarEl.setAttribute("aria-hidden", hidden ? "true" : "false");
  }

  function syncNavState() {
    const expanded = isDesktopNav()
      ? !navIsCollapsed()
      : document.body.classList.contains("sidebar-open");
    if (sidebarToggle) {
      sidebarToggle.setAttribute("aria-expanded", expanded ? "true" : "false");
      sidebarToggle.setAttribute("aria-label", expanded ? "Close navigation" : "Open navigation");
      sidebarToggle.setAttribute("title", expanded ? "Close navigation" : "Open navigation");
    }
    if (navCollapseBtn) {
      navCollapseBtn.setAttribute("aria-expanded", expanded && isDesktopNav() ? "true" : "false");
      navCollapseBtn.setAttribute("aria-label", "Collapse navigation");
      navCollapseBtn.setAttribute("title", "Collapse navigation");
    }
  }

  function setSidebar(open) {
    if (open && !isDesktopNav()) {
      document.body.classList.add("sidebar-open");
    } else {
      document.body.classList.remove("sidebar-open");
    }
    setPanelInert(isDesktopNav() ? navIsCollapsed() : !open);
    syncNavState();
  }

  function setNavCollapsed(collapsed) {
    if (collapsed) {
      document.documentElement.classList.add("nav-collapsed");
    } else {
      document.documentElement.classList.remove("nav-collapsed");
    }
    try { localStorage.setItem("gtb_nav", collapsed ? "collapsed" : "open"); } catch (e) {}
    setSidebar(false);
    const focusTarget = collapsed ? navOpenBtn : navCollapseBtn;
    if (focusTarget) focusTarget.focus();
  }

  setSidebar(false);

  if (sidebarToggle) {
    sidebarToggle.addEventListener("click", () => {
      if (isDesktopNav()) return;
      setSidebar(!document.body.classList.contains("sidebar-open"));
    });
  }
  if (navCollapseBtn) {
    navCollapseBtn.addEventListener("click", () => setNavCollapsed(true));
  }
  if (navOpenBtn) {
    navOpenBtn.addEventListener("click", () => setNavCollapsed(false));
  }
  // Delegated so the backdrop and panel close buttons always work.
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-sidebar-close]")) setSidebar(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !isDesktopNav()) setSidebar(false);
  });
  // Choosing a page closes the phone drawer; the desktop panel stays put.
  if (sidebarEl) {
    sidebarEl.addEventListener("click", (event) => {
      if (!isDesktopNav() && event.target.closest("a")) setSidebar(false);
    });
    sidebarEl.addEventListener("submit", () => {
      if (!isDesktopNav()) setSidebar(false);
    });
  }
  // Restored bfcache pages and resized windows must not leave it stuck open.
  window.addEventListener("pageshow", () => setSidebar(false));
  window.addEventListener("resize", () => {
    setSidebar(document.body.classList.contains("sidebar-open"));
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

  /* Theme switch (light / dark). The choice is stored in a cookie so every
     page is rendered in the same mode, plus localStorage for older sessions. */
  const themeToggle = $("[data-theme-toggle]");
  function syncThemeState() {
    if (!themeToggle) return;
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    const label = isDark ? "Switch to light mode" : "Switch to dark mode";
    themeToggle.setAttribute("aria-pressed", isDark ? "true" : "false");
    themeToggle.setAttribute("aria-label", label);
    themeToggle.setAttribute("title", label);
  }
  function applyTheme(isDark, persist) {
    if (isDark) {
      document.documentElement.setAttribute("data-theme", "dark");
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
    if (persist) {
      const value = isDark ? "dark" : "light";
      document.cookie = "gtb_theme=" + value + "; path=/; max-age=31536000; SameSite=Lax";
      try { localStorage.setItem("gtb_theme", value); } catch (e) {}
    }
    syncThemeState();
  }
  syncThemeState();
  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      applyTheme(document.documentElement.getAttribute("data-theme") !== "dark", true);
    });
  }
  // Keep other open tabs in step with the chosen mode.
  window.addEventListener("storage", (event) => {
    if (event.key === "gtb_theme") applyTheme(event.newValue === "dark", false);
  });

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

  /* Demo sign-in helper: fill the fixed demo credentials. */
  $$("[data-demo-fill]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const email = $("#email");
      const password = $("#password");
      if (email && btn.dataset.demoEmail) email.value = btn.dataset.demoEmail;
      if (password && btn.dataset.demoPassword) password.value = btn.dataset.demoPassword;
      if (password) password.focus();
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
