/* ============================================================
   NEMSU CCMS — Main JavaScript
   ============================================================ */

document.addEventListener('DOMContentLoaded', function () {

  /* ── Modern UI: typing effect ───────────────────────────── */
  (function initTypingEffects() {
    return;

    document.querySelectorAll('.page-title').forEach(function(el) {
      if (!el.dataset.typing) {
        el.dataset.typing = el.textContent.trim();
        el.dataset.typingSpeed = el.dataset.typingSpeed || '75';
      }
    });

    const els = document.querySelectorAll('[data-typing]');
    if (!els.length) return;

    function typeText(el) {
      const text = el.getAttribute('data-typing') || el.textContent.trim();
      const speed = parseInt(el.dataset.typingSpeed || '70', 10);
      const delay = parseInt(el.dataset.typingDelay || '0', 10);
      el.textContent = '';
      el.classList.add('typing-cursor');
      let i = 0;
      function tick() {
        if (i < text.length) {
          el.textContent += text.charAt(i++);
          setTimeout(tick, speed);
        } else {
          el.classList.remove('typing-cursor');
        }
      }
      setTimeout(tick, delay);
    }

    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    const observer = new IntersectionObserver(function(entries) {
      entries.forEach(function(entry) {
        if (!entry.isIntersecting) return;
        const el = entry.target;
        if (el.dataset.typingDone) return;
        el.dataset.typingDone = '1';
        typeText(el);
        observer.unobserve(el);
      });
    }, { threshold: 0.2 });

    els.forEach(function(el) { observer.observe(el); });
  })();

  /* ── Modern UI: scroll reveal ───────────────────────────── */
  (function initScrollReveal() {
    const targets = document.querySelectorAll(
      '.student-panel, .card-modern, .feature-card, .content-section, .announcement-item, .login-card, .reveal-on-scroll'
    );
    if (!targets.length || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    targets.forEach(function(el) { el.classList.add('reveal-on-scroll'); });

    const observer = new IntersectionObserver(function(entries) {
      entries.forEach(function(entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.08, rootMargin: '0px 0px -40px 0px' });

    targets.forEach(function(el) { observer.observe(el); });
  })();

  /* ── Theme Toggle (Light Mode Default on Mobile) ───────────────────── */
  const themeToggle = document.getElementById('theme-toggle');
  
  // Check if mobile device
  function isMobile() {
    return window.innerWidth <= 768;
  }
  
  // Always default to light mode
  const defaultTheme = 'light';
  const savedTheme = localStorage.getItem('theme') || defaultTheme;
  document.documentElement.setAttribute('data-bs-theme', savedTheme);
  updateThemeIcon(savedTheme);

  if (themeToggle) {
    themeToggle.addEventListener('click', function() {
      const currentTheme = document.documentElement.getAttribute('data-bs-theme');
      const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-bs-theme', newTheme);
      localStorage.setItem('theme', newTheme);
      updateThemeIcon(newTheme);
    });
  }

  function updateThemeIcon(theme) {
    const icon = document.querySelector('#theme-toggle i');
    if (icon) {
      icon.className = theme === 'dark' ? 'fas fa-sun' : 'fas fa-moon';
    }
  }

  /* ── Bootstrap: Tooltips ────────────────────────────────── */
  document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(el => {
    new bootstrap.Tooltip(el, { trigger: 'hover focus' });
  });

  /* ── Bootstrap: Popovers ────────────────────────────────── */
  document.querySelectorAll('[data-bs-toggle="popover"]').forEach(el => {
    new bootstrap.Popover(el);
  });

  /* ── Auto-dismiss alerts ────────────────────────────────── */
  document.querySelectorAll('.alert.alert-dismissible').forEach(alert => {
    const delay = alert.classList.contains('alert-success') ? 3500 : 6000;
    setTimeout(() => {
      try { bootstrap.Alert.getOrCreateInstance(alert).close(); } catch (_) {}
    }, delay);
  });

  /* ─────────────────────────────────────────────────────────
     CHANGE 2 — Detect login state and hide public nav links.

     STRATEGY A (server-rendered — recommended):
       On every dashboard page your backend renders, add
       data-logged-in="true" to the <body> tag and optionally
       a <meta> tag so JS can also read it:
         <meta name="ccms-logged-in" content="true">
         <meta name="ccms-user-role" content="admin">   <!-- or "student" -->

       The CSS rule  body[data-logged-in="true"] .nav-public-links
       already handles hiding. The block below just makes sure the
       attribute is present when the meta tag says so, in case
       a template forgets to add it to <body> directly.

     STRATEGY B (session storage fallback):
       After a successful login POST the server can redirect to the
       dashboard — but if you want the JS to handle it client-side,
       call  CCMS.setLoginState(role)  before redirecting and the
       state will persist via sessionStorage for the tab's lifetime.
     ──────────────────────────────────────────────────────── */
  (function initLoginState () {
    // Read from meta tag set by the server
    const meta = document.querySelector('meta[name="ccms-logged-in"]');
    const fromMeta = meta && meta.content === 'true';

    // Read from sessionStorage (client-side login flow)
    const fromSession = sessionStorage.getItem('ccms-logged-in') === 'true';

    if (fromMeta || fromSession) {
      document.body.setAttribute('data-logged-in', 'true');

      // Also persist to sessionStorage so other tab navigations keep it
      if (fromMeta) {
        sessionStorage.setItem('ccms-logged-in', 'true');
        const roleMeta = document.querySelector('meta[name="ccms-user-role"]');
        if (roleMeta) sessionStorage.setItem('ccms-user-role', roleMeta.content);
      }
    } else {
      // No login signal — ensure attribute is absent (public pages)
      document.body.removeAttribute('data-logged-in');
    }
  })();

  (function initSidebarAutoHide() {
    const body = document.body;
    const revealButton = document.getElementById('appMenuToggleBtn');
    const sidebar = document.querySelector('.sidebar-modern.app-sidebar');
    const sidebarLinks = Array.from(document.querySelectorAll('.sidebar-modern .nav-link'))
      .filter(link => {
        const href = link.getAttribute('href');
        if (!href || href === '#' || href.startsWith('javascript:')) return false;
        if (link.hasAttribute('data-bs-toggle') || link.hasAttribute('data-bs-target')) return false;
        return true;
      });

    const plusActionControls = Array.from(document.querySelectorAll('a, button'))
      .filter(el => {
        if (el.closest('.sidebar-modern.app-sidebar') || el.closest('#appMenuToggleBtn')) return false;
        return !!el.querySelector('i.fas.fa-plus, i.fas.fa-plus-circle, i.fas.fa-file-plus, i.fas.fa-file-circle-plus');
      });

    function hidePlusActions() {
      plusActionControls.forEach(el => {
        el.dataset._ccmsSavedDisplay = el.style.display || '';
        el.style.display = 'none';
      });
    }

    function restorePlusActions() {
      plusActionControls.forEach(el => {
        el.style.display = el.dataset._ccmsSavedDisplay || '';
        delete el.dataset._ccmsSavedDisplay;
      });
    }

    function setMenuOpen(open) {
      if (!sidebar) return;
      if (open) {
        body.classList.add('menu-open');
        body.classList.remove('menu-hidden-after-select');
        sessionStorage.removeItem('ccmsMenuHidden');
      } else {
        body.classList.remove('menu-open');
      }
    }

    function setMenuHiddenState(hidden) {
      if (hidden) {
        body.classList.add('menu-hidden-after-select');
        hidePlusActions();
      } else {
        body.classList.remove('menu-hidden-after-select');
        restorePlusActions();
      }
    }

    const restoreState = sessionStorage.getItem('ccmsMenuHidden') === 'true';
    if (restoreState) {
      // Restore the hidden state on load for both mobile and desktop
      setMenuHiddenState(true);
    }

    function openSidebarAtCurrentPosition() {
      if (!sidebar || !revealButton) return;
      const rect = revealButton.getBoundingClientRect();
      const topInDocument = window.scrollY + rect.top;
      document.body.style.setProperty('--sidebar-anchor-top', `${topInDocument}px`);
      body.classList.add('menu-open-anchored');
      setMenuOpen(true);
    }

    if (revealButton) {
      revealButton.addEventListener('click', function () {
        setMenuHiddenState(false);
        if (window.innerWidth <= 991.98) {
          openSidebarAtCurrentPosition();
        } else {
          setMenuOpen(true);
        }
      });
    }

    sidebarLinks.forEach(link => {
      link.addEventListener('click', function () {
        // Force hide menu immediately (desktop and mobile) to give selected menu full width
        try { sessionStorage.setItem('ccmsMenuHidden', 'true'); } catch (e) { /* ignore */ }
        setMenuOpen(false);
        setMenuHiddenState(true);
        // Ensure the reveal/menu button is visible so user can reopen
        const revealBtn = document.getElementById('appMenuToggleBtn');
        if (revealBtn) { revealBtn.style.display = 'inline-flex'; revealBtn.style.opacity = 1; }
      });
    });

    document.addEventListener('click', function (event) {
      if (!sidebar || !body.classList.contains('menu-open')) return;
      if (event.target.closest('.sidebar-modern.app-sidebar') || event.target.closest('#appMenuToggleBtn')) return;
      if (window.innerWidth <= 991.98) {
        sessionStorage.removeItem('ccmsMenuHidden');
        setMenuOpen(false);
        setMenuHiddenState(false);
      }
    });

    window.addEventListener('resize', function () {
      if (window.innerWidth > 991.98) {
        if (body.classList.contains('menu-open')) {
          body.classList.remove('menu-open');
        }
        body.classList.remove('menu-open-anchored');
        body.style.removeProperty('--sidebar-anchor-top');
        sessionStorage.removeItem('ccmsMenuHidden');
        setMenuHiddenState(false);
      }
    });
  })();

  /* ─────────────────────────────────────────────────────────
     CHANGE 2 — Dashboard title banner: automatically inject
     the banner on any page that has class="dashboard-page" on
     its <body>, as a convenience for templates that don't
     include the HTML block manually.

     Preferred approach: add the HTML block manually after </nav>
     in each dashboard template. This JS is a fallback only.
     ──────────────────────────────────────────────────────── */
  (function injectDashboardBanner () {
    if (!document.body.classList.contains('dashboard-page')) return;
    if (document.querySelector('.dashboard-title-banner')) return; // already present

    const nav = document.querySelector('.navbar');
    if (!nav) return;

    const banner = document.createElement('div');
    banner.className = 'dashboard-title-banner';
    banner.innerHTML = `
      <div class="container-fluid px-4">
        <p class="dashboard-title-main">
          North Eastern Mindanao State University
        </p>
        <p class="dashboard-title-sub">
          Complaint and Concern Management System (NEMSU CCMS)
        </p>
      </div>`;
    nav.insertAdjacentElement('afterend', banner);
  })();

  /* ── Form submit: show loading state ───────────────────── */
  document.querySelectorAll('form').forEach(form => {
    form.addEventListener('submit', function () {
      const btn = this.querySelector('button[type="submit"]');
      if (!btn || btn.dataset.noLoading) return;
      btn.disabled = true;
      btn.dataset.originalText = btn.innerHTML;
      btn.innerHTML = '<span class="loading me-2"></span>Processing…';
      // Re-enable after 15s as a fallback
      setTimeout(() => {
        btn.disabled = false;
        btn.innerHTML = btn.dataset.originalText || btn.innerHTML;
      }, 15000);
    });
  });

  /* ── Password strength ──────────────────────────────────── */
  document.querySelectorAll('input[type="password"]').forEach(input => {
    let wrapper = input.closest('.password-field-wrapper');
    if (!wrapper) return;

    let bar   = wrapper.querySelector('.password-strength-bar');
    let fill  = wrapper.querySelector('.password-strength-fill');
    let label = wrapper.querySelector('.password-strength-label');

    if (!bar) {
      bar  = document.createElement('div');
      bar.className = 'password-strength-bar';
      fill = document.createElement('div');
      fill.className = 'password-strength-fill';
      bar.appendChild(fill);
      wrapper.appendChild(bar);
    }

    if (!label) {
      label = document.createElement('div');
      label.className = 'form-text password-strength-label';
      wrapper.appendChild(label);
    }

    const levels = ['', 'Too short', 'Weak', 'Fair', 'Strong', 'Very Strong'];
    const colors = ['', '#dc2626', '#b45309', '#4f87f5', '#16a34a', '#16a34a'];

    input.addEventListener('input', function () {
      const v = this.value;
      let score = 0;
      if (v.length >= 8)  score++;
      if (v.length >= 12) score++;
      if (/[a-z]/.test(v) && /[A-Z]/.test(v)) score++;
      if (/\d/.test(v))   score++;
      if (/[^a-zA-Z\d]/.test(v)) score++;
      score = Math.min(score, 5);

      const pct = [0, 20, 40, 60, 80, 100][score];
      bar.className = `password-strength-bar strength-${score}`;
      fill.style.width  = pct + '%';
      fill.style.background = colors[score];
      label.textContent = v.length ? levels[score] : '';
      label.style.color = colors[score];
    });
  });

  /* ── Password toggle visibility ─────────────────────────── */
  document.querySelectorAll('.password-toggle-btn').forEach(btn => {
    btn.addEventListener('click', function () {
      const target = document.querySelector(this.dataset.target);
      if (!target) return;
      const isPass = target.type === 'password';
      target.type  = isPass ? 'text' : 'password';
      const icon   = this.querySelector('i');
      if (icon) {
        icon.classList.toggle('fa-eye',       !isPass);
        icon.classList.toggle('fa-eye-slash',  isPass);
      }
    });
  });

  /* ── Character counter for textareas ───────────────────── */
  document.querySelectorAll('textarea[maxlength]').forEach(ta => {
    const max = parseInt(ta.getAttribute('maxlength'));
    let counter = ta.parentNode.querySelector('.char-counter');
    if (!counter) {
      counter = document.createElement('div');
      counter.className = 'form-text text-end char-counter';
      ta.parentNode.appendChild(counter);
    }

    const update = () => {
      const len = ta.value.length;
      counter.textContent = `${len} / ${max}`;
      counter.style.color = len > max * 0.9
        ? 'var(--clr-warning)'
        : len >= max
          ? 'var(--clr-danger)'
          : 'var(--text-muted)';
    };

    ta.addEventListener('input', update);
    update();
  });

  /* ── File upload preview ────────────────────────────────── */
  document.querySelectorAll('input[type="file"]').forEach(input => {
    input.addEventListener('change', function () {
      const preview = this.closest('.file-upload-wrapper')?.querySelector('.file-preview');
      if (!preview || !this.files.length) return;

      const file   = this.files[0];
      const sizeMB = (file.size / 1024 / 1024).toFixed(2);

      if (file.type.startsWith('image/')) {
        const reader = new FileReader();
        reader.onload = e => {
          preview.innerHTML = `
            <div class="d-flex align-items-center gap-2 mt-2 p-2 rounded-2 border" style="border-color:var(--border-subtle)!important">
              <img src="${e.target.result}" style="max-height:80px;border-radius:var(--r-sm);object-fit:cover">
              <div>
                <div class="text-sm fw-500">${CCMS.escape(file.name)}</div>
                <div class="text-muted" style="font-size:.75rem">${sizeMB} MB</div>
              </div>
            </div>`;
        };
        reader.readAsDataURL(file);
      } else {
        const ext = file.name.split('.').pop().toUpperCase();
        preview.innerHTML = `
          <div class="d-flex align-items-center gap-2 mt-2 p-2 rounded-2 alert-info" style="border-radius:var(--r-sm)">
            <i class="fas fa-file-alt" style="color:var(--clr-info);font-size:1.25rem"></i>
            <div>
              <div class="text-sm fw-500">${CCMS.escape(file.name)}</div>
              <div style="font-size:.75rem;opacity:.7">${ext} · ${sizeMB} MB</div>
            </div>
          </div>`;
      }
    });
  });

  /* ── Smooth scroll for anchor links ────────────────────── */
  document.querySelectorAll('a[href^="#"]').forEach(a => {
    a.addEventListener('click', function (e) {
      const target = document.querySelector(this.getAttribute('href'));
      if (!target) return;
      e.preventDefault();
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  });

  /* ── Inline confirm for danger actions ──────────────────── */
  document.querySelectorAll('[data-confirm]').forEach(el => {
    el.addEventListener('click', function (e) {
      if (!confirm(this.dataset.confirm || 'Are you sure?')) {
        e.preventDefault();
        e.stopPropagation();
      }
    });
  });

  /* ── Page load stagger animation ────────────────────────── */
  document.querySelectorAll('.fade-in-up').forEach((el, i) => {
    el.style.animationDelay = `${i * 55}ms`;
  });

  /* ── Auto-update relative timestamps ────────────────────── */
  const updateRelativeTimes = () => {
    document.querySelectorAll('[data-timestamp]').forEach(el => {
      const ts = parseInt(el.dataset.timestamp);
      if (!isNaN(ts)) el.textContent = CCMS.timeAgo(ts);
    });
  };
  updateRelativeTimes();
  setInterval(updateRelativeTimes, 60000);

  /* ── Mobile Textarea Enhancement ─────────────────────── */
  document.addEventListener('DOMContentLoaded', function() {
    // Enhance all textareas for mobile
    document.querySelectorAll('textarea').forEach(textarea => {
      CCMS.enhanceTextareaForMobile(textarea);
    });
    
    // Add mobile text formatting buttons if needed
    if (CCMS.isMobile()) {
      const textareas = document.querySelectorAll('textarea');
      textareas.forEach(textarea => {
        const container = textarea.parentElement;
        if (container) {
          // Add formatting toolbar for mobile
          const toolbar = document.createElement('div');
          toolbar.className = 'mobile-formatting-toolbar';
          toolbar.innerHTML = `
            <button type="button" onclick="CCMS.insertFormat(this, 'bold')" title="Bold">
              <i class="fas fa-bold"></i>
            </button>
            <button type="button" onclick="CCMS.insertFormat(this, 'italic')" title="Italic">
              <i class="fas fa-italic"></i>
            </button>
            <button type="button" onclick="CCMS.insertFormat(this, 'underline')" title="Underline">
              <i class="fas fa-underline"></i>
            </button>
          `;
          container.insertBefore(toolbar, textarea);
        }
      });
    }
  });

  /* Add insertFormat method to CCMS */
  CCMS.insertFormat = function(button, format) {
    const textarea = button.closest('.mobile-formatting-toolbar, textarea')?.querySelector('textarea');
    if (!textarea) return;
    
    const start = textarea.selectionStart;
    const end = textarea.selectionEnd;
    const selectedText = textarea.value.substring(start, end);
    
    let formattedText = '';
    switch(format) {
      case 'bold':
        formattedText = `*${selectedText}*`;
        break;
      case 'italic':
        formattedText = `/${selectedText}/`;
        break;
      case 'underline':
        formattedText = `_${selectedText}_`;
        break;
    }
    
    textarea.value = textarea.value.substring(0, start) + formattedText + textarea.value.substring(end);
    textarea.focus();
    textarea.setSelectionRange(start + formattedText.length, start + formattedText.length);
  };

  
  /* ── Notification bell dropdown ─────────────────────────── */
  const notifBell = document.querySelector('.notification-bell');
  if (notifBell) {
    notifBell.addEventListener('click', function () {
      const dot = this.querySelector('.badge-dot');
      if (dot) dot.style.display = 'none';
    });
  }

  /* ── Table row click-through ─────────────────────────────── */
  document.querySelectorAll('tr[data-href]').forEach(row => {
    row.style.cursor = 'pointer';
    row.addEventListener('click', function (e) {
      if (e.target.tagName === 'A' || e.target.tagName === 'BUTTON' || e.target.closest('a,button')) return;
      window.location.href = this.dataset.href;
    });
  });

  /* ── Live search filter ─────────────────────────────────── */
  document.querySelectorAll('[data-search-target]').forEach(input => {
    const targetId = input.dataset.searchTarget;
    const target   = document.getElementById(targetId);
    if (!target) return;

    const rows  = target.querySelectorAll('[data-searchable]');
    const empty = target.querySelector('.search-empty-state');

    input.addEventListener('input', function () {
      const q = this.value.trim().toLowerCase();
      let visible = 0;

      rows.forEach(row => {
        const text = (row.dataset.searchable || row.textContent).toLowerCase();
        const show = !q || text.includes(q);
        row.style.display = show ? '' : 'none';
        if (show) visible++;
      });

      if (empty) empty.style.display = visible === 0 ? '' : 'none';
    });
  });

  /* ── Keyboard shortcuts ─────────────────────────────────── */
  document.addEventListener('keydown', function (e) {
    // Ctrl+/ → focus search
    if ((e.ctrlKey || e.metaKey) && e.key === '/') {
      e.preventDefault();
      const s = document.querySelector('[data-search-target], input[type="search"]');
      if (s) { s.focus(); s.select(); }
    }
    // Escape → close modal
    if (e.key === 'Escape') {
      const open = document.querySelector('.modal.show');
      if (open) bootstrap.Modal.getInstance(open)?.hide();
    }
  });

  /* ── Modal cleanup: remove stray backdrops if a modal fails to open ───────────────── */
  function cleanupStrayBackdrops() {
    try {
      document.querySelectorAll('.modal-backdrop').forEach(el => el.remove());
      if (!document.querySelector('.modal.show')) {
        document.body.classList.remove('modal-open');
        document.body.style.paddingRight = '';
      }
    } catch (err) { console.warn('cleanupStrayBackdrops error', err); }
  }

  // When any element with data-bs-toggle="modal" is clicked, ensure we remove stray backdrops
  document.addEventListener('click', function (e) {
    const toggle = e.target.closest('[data-bs-toggle="modal"]');
    if (!toggle) return;
    const target = toggle.getAttribute('data-bs-target') || toggle.getAttribute('data-target');
    if (!target) return;
    // If the modal doesn't show within 700ms, remove stray backdrop
    setTimeout(function () {
      try {
        const modalEl = document.querySelector(target);
        if (!modalEl) { cleanupStrayBackdrops(); return; }
        if (!modalEl.classList.contains('show')) cleanupStrayBackdrops();
      } catch (err) { cleanupStrayBackdrops(); }
    }, 700);
  });

  /* Robust modal lifecycle guard: listen for Bootstrap modal events and body class changes
     to detect failures to open and remove stray backdrops immediately. */
  (function modalLifecycleGuard() {
    try {
      // If Bootstrap events are available, watch them
      document.addEventListener('show.bs.modal', function (e) {
        const modalEl = e.target;
        // If modal is not shown after short delay, cleanup
        setTimeout(function () {
          try {
            if (!modalEl.classList.contains('show')) {
              console.warn('Modal did not finish showing, cleaning up backdrop for', modalEl);
              cleanupStrayBackdrops();
            }
          } catch (err) { cleanupStrayBackdrops(); }
        }, 600);
      });

      document.addEventListener('hidden.bs.modal', function () {
        // Ensure no leftover backdrops remain after any modal hides
        cleanupStrayBackdrops();
      });

      // If a backdrop is clicked but no modal is present, remove it
      document.addEventListener('click', function (e) {
        if (e.target && e.target.classList && e.target.classList.contains('modal-backdrop')) {
          if (!document.querySelector('.modal.show')) cleanupStrayBackdrops();
        }
      });

      // Observe body class changes (modal-open) and cleanup if inconsistent
      const obs = new MutationObserver(function (mutations) {
        mutations.forEach(function (m) {
          if (m.attributeName === 'class') {
            if (document.body.classList.contains('modal-open') && !document.querySelector('.modal.show')) {
              setTimeout(cleanupStrayBackdrops, 250);
            }
          }
        });
      });
      obs.observe(document.body, { attributes: true, attributeFilter: ['class'] });
    } catch (e) {
      console.warn('modalLifecycleGuard init failed', e);
    }
  })();

  /* ── Stat card count-up ─────────────────────────────────── */
  const observeStats = new IntersectionObserver((entries) => {
    entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      const el  = entry.target;
      const end = parseInt(el.dataset.countTo, 10);
      if (isNaN(end)) return;
      observeStats.unobserve(el);
      CCMS.countUp(el, end);
    });
  }, { threshold: 0.4 });

  document.querySelectorAll('.stat-number[data-count-to]').forEach(el => {
    observeStats.observe(el);
  });

  /* ─────────────────────────────────────────────────────────
     CHANGE 1 — Complaint form: auto-apply layout classes.

     If your HTML already uses the .cf-row / .cf-group classes
     from the CSS, this block does nothing extra.

     If your form uses the default Bootstrap grid (col-md-* etc.)
     but has id="complaint-form", this block restructures it
     automatically so you don't have to touch your HTML template.

     It looks for inputs/selects by their name attribute:
       name="category"    → Category  (cf-group--category)
       name="date"        → Date       (cf-group--date)
       name="time"        → Time       (cf-group--time)
       name="location"    → Location   (cf-group--full, row 2)
       name="description" → Description (cf-group--full textarea, row 3)

     Rename the name values below if your form uses different names.
     ──────────────────────────────────────────────────────── */
  (function initComplaintForm () {
    const form = document.getElementById('complaint-form');
    if (!form) return;
    // Skip if already structured
    if (form.querySelector('.cf-row')) return;

    // Field name mapping → CSS modifier class
    const fieldMap = {
      category:    'cf-group--category',
      date:        'cf-group--date',
      time:        'cf-group--time',
      location:    'cf-group--full',
      description: 'cf-group--full',
    };

    // Collect existing .mb-3 / .form-group wrappers
    const existingGroups = [...form.querySelectorAll('.mb-3, .form-group, [data-cf-field]')];
    if (!existingGroups.length) return;

    // Separate into the three logical rows
    const row1Fields    = ['category', 'date', 'time'];
    const row2Fields    = ['location'];
    const row3Fields    = ['description'];

    function buildRow (fieldNames, extraClass = '') {
      const row = document.createElement('div');
      row.className = `cf-row${extraClass ? ' ' + extraClass : ''}`;

      fieldNames.forEach(name => {
        // Find the group whose input/select/textarea matches `name`
        const el = form.querySelector(`[name="${name}"]`);
        if (!el) return;

        // Walk up to the nearest wrapper div
        let group = el.closest('.mb-3, .form-group') || el.parentElement;

        // Detach from current position
        group.remove();

        // Apply cf-group classes
        group.classList.add('cf-group', fieldMap[name] || 'cf-group--full');

        row.appendChild(group);
      });

      return row;
    }

    // Find a stable anchor — the first field's current parent in the form
    const firstEl    = form.querySelector('[name="category"], [name="date"], [name="time"], [name="location"], [name="description"]');
    const anchor     = firstEl ? (firstEl.closest('.mb-3, .form-group') || firstEl.parentElement) : null;
    const insertBefore = anchor ? anchor.parentElement : form;

    const row1 = buildRow(row1Fields, 'cf-row--inline');
    const row2 = buildRow(row2Fields);
    const row3 = buildRow(row3Fields);

    // Append rows in order to the form (or a specific container)
    [row1, row2, row3].forEach(row => {
      if (row.children.length) form.appendChild(row);
    });
  })();

  /* ── Print page ─────────────────────────────────────────── */
  window.printPage = () => window.print();

  /* ── Toast notification helper ──────────────────────────── */
  window.showToast = CCMS.toast;

  console.info('%cNEMSU CCMS loaded ✓', 'color:#1a56db;font-weight:600;font-size:13px');
});


/* ============================================================
   CCMS Utility Library
   ============================================================/* ── CCMS Utility Library ─────────────────────────── */
const CCMS = {
  
  /* Format a JS Date/string to "Month D, YYYY h:mm AM/PM" */
  formatDate(dateString, opts = {}) {
    const d = new Date(dateString);
    if (isNaN(d)) return '—';
    return d.toLocaleDateString('en-PH', {
      year:   'numeric',
      month:  'long',
      day:    'numeric',
      hour:   '2-digit',
      minute: '2-digit',
      ...opts,
    });
  },

  /* Enhanced text formatting with sysmetm support */
  formatText(text, options = {}) {
    if (!text) return '';
    
    // Mobile-friendly text size
    const isMobile = window.innerWidth <= 768;
    const fontSize = isMobile ? '16px' : '14px';
    
    // Apply sysmetm formatting if supported
    let formattedText = text;
    if (typeof document !== 'undefined' && 'sysmetm' in document.documentElement.style) {
      try {
        // Use sysmetm for text styling
        formattedText = text.replace(/\*\*(.*?)\*\*/g, (match) => {
          if (match && match[1]) {
            const content = match[1].trim();
            return `<span style="font-size: ${fontSize}; color: #333; background: #f0f0f; padding: 2px 4px; border-radius: 3px; display: inline-block;">${content}</span>`;
          }
          return match[0];
        });
        
        // Apply additional text enhancements
        if (options.bold) {
          formattedText = formattedText.replace(/\*\*(.*?)\*\*/g, (match) => {
            if (match && match[1]) {
              const content = match[1].trim();
              return `<span style="font-size: ${fontSize}; font-weight: bold; color: #333;">${content}</span>`;
            }
            return match[0];
          });
        }
        
        if (options.italic) {
          formattedText = formattedText.replace(/\*\/(.*?)\/\*/g, (match) => {
            if (match && match[1]) {
              const content = match[1].trim();
              return `<span style="font-size: ${fontSize}; font-style: italic; color: #333;">${content}</span>`;
            }
            return match[0];
          });
        }
        
        if (options.underline) {
          formattedText = formattedText.replace(/\*_(.*?)_\*/g, (match) => {
            if (match && match[1]) {
              const content = match[1].trim();
              return `<span style="font-size: ${fontSize}; text-decoration: underline; color: #333;">${content}</span>`;
            }
            return match[0];
          });
        }
      } catch (e) {
        // Fallback if sysmetm fails
        console.warn('Sysmetm formatting not available:', e);
      }
    }
    
    return formattedText;
  },

  /* Mobile text utilities */
  isMobile() {
    return window.innerWidth <= 768;
  },
  
  /* Enhanced textarea handling for mobile */
  enhanceTextareaForMobile(textarea) {
    if (this.isMobile() && textarea) {
      textarea.style.fontSize = '16px';
      textarea.style.lineHeight = '1.5';
      
      // Add mobile-specific attributes
      textarea.setAttribute('inputmode', 'text');
      textarea.setAttribute('autocorrect', 'on');
      textarea.setAttribute('spellcheck', 'false');
      textarea.setAttribute('autocomplete', 'off');
    }
  },

  /* Relative time: "2 hours ago", "3 days ago", etc. */
  timeAgo(timestamp) {
    const now  = Date.now();
    const diff = Math.floor((now - timestamp) / 1000);
    if (diff < 60)     return 'just now';
    if (diff < 3600)   return `${Math.floor(diff / 60)} min ago`;
    if (diff < 86400)  return `${Math.floor(diff / 3600)} hr ago`;
    if (diff < 604800) return `${Math.floor(diff / 86400)} day${Math.floor(diff / 86400) > 1 ? 's' : ''} ago`;
    return CCMS.formatDate(new Date(timestamp), { year: 'numeric', month: 'short', day: 'numeric', hour: undefined, minute: undefined });
  },

  /* Truncate text with ellipsis */
  truncate(text, max = 80) {
    if (!text) return '';
    return text.length <= max ? text : text.slice(0, max) + '…';
  },

  /* Escape HTML to prevent XSS */
  escape(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  },

  /* Validate email */
  validateEmail(email) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
  },

  /* Validate Philippine mobile: 09xxxxxxxxx or +639xxxxxxxxx */
  validatePHMobile(num) {
    return /^(09|\+639)\d{9}$/.test(num.replace(/\s/g, ''));
  },

  /* Smooth count-up animation for stat numbers */
  countUp(el, end, duration = 900) {
    const start   = 0;
    const startTs = performance.now();
    const step = ts => {
      const elapsed  = ts - startTs;
      const progress = Math.min(elapsed / duration, 1);
      const eased    = 1 - Math.pow(1 - progress, 3);
      el.textContent = Math.round(start + eased * (end - start)).toLocaleString();
      if (progress < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  },

  /* Toast notification */
  toast(message, type = 'info', duration = 4000) {
    let container = document.getElementById('toast-container');
    if (!container) {
      container = document.createElement('div');
      container.id = 'toast-container';
      container.className = 'toast-container position-fixed bottom-0 end-0 p-3';
      container.style.zIndex = '9999';
      document.body.appendChild(container);
    }

    const icons   = { success: '✓', danger: '✕', warning: '⚠', info: 'ℹ' };
    const toastEl = document.createElement('div');
    toastEl.className = 'toast align-items-center show';
    toastEl.style.cssText = `
      background: var(--surface);
      border: 1px solid var(--border-subtle);
      border-left: 4px solid var(--clr-${type === 'error' ? 'danger' : type});
      border-radius: var(--r-md);
      box-shadow: var(--shadow-lg);
      min-width: 280px;
      max-width: 360px;
      animation: fadeInUp .25s var(--ease) both;
    `;
    toastEl.innerHTML = `
      <div class="d-flex align-items-start p-3 gap-2">
        <span style="color:var(--clr-${type === 'error' ? 'danger' : type});font-weight:700;flex-shrink:0">${icons[type] || icons.info}</span>
        <div style="font-size:.875rem;flex:1;color:var(--text-primary)">${CCMS.escape(message)}</div>
        <button type="button" style="background:none;border:none;cursor:pointer;color:var(--text-muted);padding:0;font-size:1rem;line-height:1" onclick="this.closest('.toast').remove()">×</button>
      </div>`;

    container.appendChild(toastEl);
    setTimeout(() => toastEl.remove(), duration);
    return toastEl;
  },

  /* Format file size */
  fileSize(bytes) {
    if (bytes < 1024)        return bytes + ' B';
    if (bytes < 1048576)     return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / 1048576).toFixed(2) + ' MB';
  },

  /* Debounce helper */
  debounce(fn, delay = 300) {
    let timer;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), delay);
    };
  },

  /* Deep copy an object */
  clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  },

  /* Export table to CSV */
  exportCSV(tableId, filename = 'export.csv') {
    const table = document.getElementById(tableId);
    if (!table) return;
    const rows = [...table.querySelectorAll('tr')];
    const csv  = rows.map(row => {
      return [...row.querySelectorAll('th,td')]
        .map(cell => `"${cell.innerText.replace(/"/g, '""')}"`)
        .join(',');
    }).join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url  = URL.createObjectURL(blob);
    const a    = Object.assign(document.createElement('a'), { href: url, download: filename });
    a.click();
    URL.revokeObjectURL(url);
  },

  /* ─────────────────────────────────────────────────────────
     CHANGE 2 — setLoginState / clearLoginState
     Call these from your login/logout handlers.

     After a successful login (client-side):
       CCMS.setLoginState('admin');        // or 'student'
       window.location.href = '/admin/dashboard';

     After logout:
       CCMS.clearLoginState();
       window.location.href = '/login';
     ──────────────────────────────────────────────────────── */
  setLoginState(role) {
    sessionStorage.setItem('ccms-logged-in', 'true');
    if (role) sessionStorage.setItem('ccms-user-role', role);
    document.body.setAttribute('data-logged-in', 'true');
  },

  clearLoginState() {
    sessionStorage.removeItem('ccms-logged-in');
    sessionStorage.removeItem('ccms-user-role');
    document.body.removeAttribute('data-logged-in');
  },

  /* ─────────────────────────────────────────────────────────
     CHANGE 2 — redirectToDashboard
     Redirect admin or student to their correct dashboard
     immediately after login. Customize the paths to match
     your actual routes.
     ──────────────────────────────────────────────────────── */
  redirectToDashboard(role) {
    const routes = {
      admin:   '/admin/dashboard',
      student: '/student/dashboard',
    };
    const url = routes[role] || '/dashboard';
    CCMS.setLoginState(role);
    window.location.href = url;
  },
};

/* Expose globally */
window.CCMS = CCMS;

// Ensure modals are appended to <body> to avoid being clipped by container overflow
document.addEventListener('DOMContentLoaded', function () {
  try {
    document.querySelectorAll('.modal').forEach(function (modalEl) {
      if (!modalEl) return;
      // If already a direct child of body, skip
      if (modalEl.parentElement === document.body) return;
      document.body.appendChild(modalEl);
    });
  } catch (err) {
    console.warn('Failed to relocate modals to body:', err);
  }
});