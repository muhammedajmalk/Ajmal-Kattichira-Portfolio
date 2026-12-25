/* ==========================================================================
   AJMAL KATTICHIRA - PORTFOLIO ADMIN DASHBOARD LOGIC
   Full REST API integration: Auth, Website Projects, Graphic Designs, Media, Settings
   ========================================================================== */

(() => {
  const API = '/api';

  const state = {
    admin: null,
    currentPage: 'dashboard',
    websiteProjects: [],
    graphicDesigns: [],
    mediaItems: [],
    settings: null,
  };

  const PAGE_META = {
    dashboard: {
      title: 'Dashboard',
      subtitle: 'Overview of your portfolio content and recent updates',
    },
    website: {
      title: 'Website Development',
      subtitle: 'Manage website development projects, live URLs, repositories, and display order',
    },
    graphic: {
      title: 'Graphic Design',
      subtitle: 'Manage graphic design works, posters, covers, and multi-image galleries',
    },
    media: {
      title: 'Media Library',
      subtitle: 'Browse, upload, and manage stored project thumbnails and design posters',
    },
    settings: {
      title: 'Site Settings',
      subtitle: 'Configure public portfolio profile details, contact information, and social links',
    },
  };

  // DOM References
  const el = {
    authLoading: document.getElementById('auth-loading'),
    loginView: document.getElementById('login-view'),
    loginForm: document.getElementById('login-form'),
    loginUsername: document.getElementById('login-username'),
    loginPassword: document.getElementById('login-password'),
    togglePwBtn: document.getElementById('toggle-password-btn'),
    loginError: document.getElementById('login-error'),
    loginSubmitBtn: document.getElementById('login-submit-btn'),

    setupView: document.getElementById('setup-view'),
    setupForm: document.getElementById('setup-form'),
    setupError: document.getElementById('setup-error'),
    setupSubmitBtn: document.getElementById('setup-submit-btn'),

    shell: document.getElementById('dashboard-shell'),
    sidebar: document.getElementById('admin-sidebar'),
    sidebarBackdrop: document.getElementById('sidebar-backdrop'),
    sidebarOpenBtn: document.getElementById('sidebar-open-btn'),
    sidebarCloseBtn: document.getElementById('sidebar-close-btn'),
    logoutBtn: document.getElementById('logout-btn'),

    pageTitle: document.getElementById('page-title'),
    pageSubtitle: document.getElementById('page-subtitle'),
    adminName: document.getElementById('admin-display-name'),
    adminUser: document.getElementById('admin-display-username'),

    toast: document.getElementById('admin-toast'),
    toastIcon: document.getElementById('admin-toast-icon'),
    toastMsg: document.getElementById('admin-toast-message'),
  };

  // Utilities
  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatBytes(bytes) {
    if (!bytes) return '0 B';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function formatRelativeDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  let toastTimer = null;
  function showToast(message, isError = false) {
    el.toastMsg.textContent = message;
    el.toast.classList.toggle('error', isError);
    el.toastIcon.className = isError
      ? 'fa-solid fa-circle-exclamation'
      : 'fa-solid fa-circle-check';
    el.toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.toast.classList.remove('show'), 3600);
  }

  async function apiFetch(path, options = {}) {
    const fetchOpts = {
      credentials: 'same-origin',
      ...options,
    };
    const isFormData = fetchOpts.body instanceof FormData;
    fetchOpts.headers = {
      ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
      ...(options.headers || {}),
    };

    const res = await fetch(`${API}${path}`, fetchOpts);
    let data = {};
    try {
      data = await res.json();
    } catch {
      data = {};
    }

    if (res.status === 401 && path !== '/admin/login/' && path !== '/admin/me/') {
      showLoginView();
      throw new Error('Your session expired. Please sign in again.');
    }

    if (!res.ok) {
      const firstErr =
        data.detail ||
        data.message ||
        (typeof data === 'object' ? Object.values(data).flat().join(' ') : '') ||
        `Request failed (${res.status})`;
      throw new Error(firstErr);
    }
    return data;
  }

  // View Switching
  function showLoginView() {
    state.admin = null;
    el.authLoading.classList.add('hidden');
    el.shell.classList.add('hidden');
    if (el.setupView) el.setupView.classList.add('hidden');
    el.loginView.classList.remove('hidden');
  }

  function showSetupView() {
    state.admin = null;
    el.authLoading.classList.add('hidden');
    el.shell.classList.add('hidden');
    el.loginView.classList.add('hidden');
    if (el.setupView) el.setupView.classList.remove('hidden');
  }

  function showDashboardShell(admin) {
    state.admin = admin;
    el.adminName.textContent = admin.full_name || admin.username;
    el.adminUser.textContent = `@${admin.username}`;
    el.authLoading.classList.add('hidden');
    el.loginView.classList.add('hidden');
    if (el.setupView) el.setupView.classList.add('hidden');
    el.shell.classList.remove('hidden');
    navigateTo(state.currentPage || 'dashboard');
  }

  function closeMobileSidebar() {
    el.sidebar.classList.remove('open');
    el.sidebarBackdrop.classList.add('hidden');
  }

  function navigateTo(pageKey) {
    state.currentPage = pageKey;
    const meta = PAGE_META[pageKey] || PAGE_META.dashboard;
    el.pageTitle.textContent = meta.title;
    el.pageSubtitle.textContent = meta.subtitle;

    document.querySelectorAll('.sidebar-nav .nav-item').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.page === pageKey);
    });
    document.querySelectorAll('.admin-page').forEach((sec) => {
      sec.classList.toggle('hidden', sec.id !== `page-${pageKey}`);
    });
    closeMobileSidebar();

    if (pageKey === 'dashboard') loadDashboard();
    if (pageKey === 'website') loadWebsiteProjects();
    if (pageKey === 'graphic') loadGraphicDesigns();
    if (pageKey === 'media') loadMediaLibrary();
    if (pageKey === 'settings') loadSiteSettings();
  }

  // Modal Helpers
  function openModal(id) {
    document.getElementById(id).classList.remove('hidden');
  }
  function closeModal(id) {
    document.getElementById(id).classList.add('hidden');
  }

  document.querySelectorAll('[data-close-modal]').forEach((btn) => {
    btn.addEventListener('click', () => closeModal(btn.dataset.closeModal));
  });

  // =========================================================================
  // AUTHENTICATION
  // =========================================================================
  async function checkSession() {
    try {
      const data = await apiFetch('/admin/status/');
      if (data.authenticated && data.admin) {
        showDashboardShell(data.admin);
        return;
      }
      if (data.setup_required) {
        showSetupView();
        return;
      }
    } catch {
      // Fall back to login view
    }
    showLoginView();
  }

  if (el.setupForm) {
    el.setupForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      el.setupError.classList.add('hidden');
      el.setupSubmitBtn.disabled = true;
      try {
        const data = await apiFetch('/admin/setup/', {
          method: 'POST',
          body: JSON.stringify({
            username: document.getElementById('setup-username').value.trim(),
            email: document.getElementById('setup-email').value.trim(),
            password: document.getElementById('setup-password').value,
          }),
        });
        showToast('Admin account created! Welcome to your Dashboard.');
        showDashboardShell(data.admin);
      } catch (err) {
        el.setupError.textContent = err.message;
        el.setupError.classList.remove('hidden');
      } finally {
        el.setupSubmitBtn.disabled = false;
      }
    });
  }

  el.togglePwBtn.addEventListener('click', () => {
    const isPassword = el.loginPassword.type === 'password';
    el.loginPassword.type = isPassword ? 'text' : 'password';
    el.togglePwBtn.querySelector('i').className = isPassword
      ? 'fa-solid fa-eye-slash'
      : 'fa-solid fa-eye';
  });

  el.loginForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    el.loginError.classList.add('hidden');
    el.loginSubmitBtn.disabled = true;
    el.loginSubmitBtn.querySelector('.btn-text').textContent = 'Signing in...';

    try {
      const data = await apiFetch('/admin/login/', {
        method: 'POST',
        body: JSON.stringify({
          username: el.loginUsername.value.trim(),
          password: el.loginPassword.value,
        }),
      });
      el.loginPassword.value = '';
      showToast('Welcome back! Signed in successfully.');
      showDashboardShell(data.admin);
    } catch (err) {
      el.loginError.textContent = err.message;
      el.loginError.classList.remove('hidden');
    } finally {
      el.loginSubmitBtn.disabled = false;
      el.loginSubmitBtn.querySelector('.btn-text').textContent = 'Sign In to Dashboard';
    }
  });

  el.logoutBtn.addEventListener('click', async () => {
    try {
      await apiFetch('/admin/logout/', { method: 'POST' });
    } catch {
      // Ignore error on logout
    }
    showToast('Logged out successfully.');
    showLoginView();
  });

  // Sidebar & Quick Action Navigation
  document.querySelectorAll('.sidebar-nav .nav-item').forEach((btn) => {
    btn.addEventListener('click', () => navigateTo(btn.dataset.page));
  });
  el.sidebarOpenBtn.addEventListener('click', () => {
    el.sidebar.classList.add('open');
    el.sidebarBackdrop.classList.remove('hidden');
  });
  el.sidebarCloseBtn.addEventListener('click', closeMobileSidebar);
  el.sidebarBackdrop.addEventListener('click', closeMobileSidebar);

  document.getElementById('qa-add-website').addEventListener('click', () => {
    navigateTo('website');
    openWebsiteModal(null);
  });
  document.getElementById('qa-add-graphic').addEventListener('click', () => {
    navigateTo('graphic');
    openGraphicModal(null);
  });
  document.getElementById('qa-media-library').addEventListener('click', () => navigateTo('media'));
  document.getElementById('qa-site-settings').addEventListener('click', () => navigateTo('settings'));
  document.getElementById('refresh-dashboard-btn').addEventListener('click', loadDashboard);

  // =========================================================================
  // 1. DASHBOARD OVERVIEW
  // =========================================================================
  async function loadDashboard() {
    try {
      const stats = await apiFetch('/admin/dashboard/');
      document.getElementById('stat-website').textContent = stats.total_website_projects;
      document.getElementById('stat-website-sub').textContent = `${stats.published_website_projects} published`;
      document.getElementById('stat-graphic').textContent = stats.total_graphic_designs;
      document.getElementById('stat-graphic-sub').textContent = `${stats.published_graphic_designs} published`;
      document.getElementById('stat-posters').textContent = stats.total_uploaded_posters;
      document.getElementById('stat-published').textContent = stats.total_published_projects;

      const banner = document.getElementById('ephemeral-storage-banner');
      if (banner && stats.storage_info) {
        const {
          is_vercel,
          is_ephemeral_db,
          has_persistent_media,
          has_blob_storage,
          has_supabase_storage,
        } = stats.storage_info;
        const hasCloudMedia = Boolean(
          has_persistent_media ?? (has_supabase_storage || has_blob_storage)
        );
        const needsWarning = Boolean(is_vercel && (is_ephemeral_db || !hasCloudMedia));
        banner.classList.toggle('hidden', !needsWarning);
        if (needsWarning) {
          const missing = [];
          if (is_ephemeral_db) missing.push('<code>DATABASE_URL</code> (Supabase PostgreSQL)');
          if (!hasCloudMedia) {
            missing.push('<code>SUPABASE_URL</code> + <code>SUPABASE_SECRET_KEY</code> (Supabase Storage) or <code>BLOB_READ_WRITE_TOKEN</code>');
          }
          const msgWrap = banner.querySelector('div');
          if (msgWrap) {
            msgWrap.innerHTML = `<strong>Temporary Serverless Storage Active:</strong> Missing ${missing.join(' and ')} in Vercel Environment Variables. Configure permanent cloud storage so changes persist across deployments.`;
          }
        }
      }

      const listEl = document.getElementById('recent-activities-list');
      const items = stats.recent_activities || [];
      if (!items.length) {
        listEl.innerHTML = '<div class="empty-state-inline">No recent activities yet.</div>';
        return;
      }

      listEl.innerHTML = items
        .map(
          (a) => `
        <div class="activity-item">
          <div>
            <div class="activity-main">
              <strong>${escapeHtml(a.admin_username)}</strong> ${escapeHtml(a.action)}
              <em>${escapeHtml(a.entity_title)}</em>
            </div>
            <div class="activity-meta">${escapeHtml(a.entity_type.replace('_', ' '))}${a.details ? ' &bull; ' + escapeHtml(a.details) : ''}</div>
          </div>
          <span class="activity-time">${escapeHtml(formatRelativeDate(a.created_at))}</span>
        </div>`
        )
        .join('');
    } catch (err) {
      showToast(err.message, true);
    }
  }

  // =========================================================================
  // 2. WEBSITE DEVELOPMENT MANAGEMENT
  // =========================================================================
  async function loadWebsiteProjects() {
    const container = document.getElementById('website-list-container');
    container.innerHTML = '<div class="empty-state"><div class="spinner" style="margin:0 auto 1rem;"></div><p>Loading Website Development projects...</p></div>';
    try {
      const data = await apiFetch('/website-projects/?scope=admin');
      state.websiteProjects = data.projects || [];
      renderWebsiteProjects();
    } catch (err) {
      container.innerHTML = `<div class="empty-state"><p>${escapeHtml(err.message)}</p></div>`;
      showToast(err.message, true);
    }
  }

  function renderWebsiteProjects() {
    const container = document.getElementById('website-list-container');
    const q = (document.getElementById('website-search').value || '').toLowerCase().trim();
    const statusFilter = document.getElementById('website-status-filter').value;

    const filtered = state.websiteProjects.filter((p) => {
      if (statusFilter === 'published' && !p.is_published) return false;
      if (statusFilter === 'draft' && p.is_published) return false;
      if (q && !`${p.title} ${p.description} ${(p.technologies || []).join(' ')}`.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });

    if (!filtered.length) {
      container.innerHTML = `
        <div class="empty-state">
          <i class="fa-solid fa-laptop-code"></i>
          <h4>No Website Development Projects Found</h4>
          <p>Click "Add Website Project" to create and publish your first web project.</p>
        </div>`;
      return;
    }

    container.innerHTML = filtered
      .map(
        (p, idx) => `
      <article class="item-card" data-website-id="${p.id}">
        <div class="item-thumb-wrap">
          ${
            p.thumbnail
              ? `<img src="${escapeHtml(p.thumbnail)}" alt="${escapeHtml(p.title)}" class="item-thumb">`
              : `<div class="thumb-placeholder"><i class="fa-solid fa-globe"></i><span>No thumbnail</span></div>`
          }
          <span class="status-pill ${p.is_published ? 'status-published' : 'status-draft'}">
            ${p.is_published ? 'Published' : 'Unpublished'}
          </span>
          <span class="order-pill">Order #${p.display_order}</span>
        </div>
        <div class="item-body">
          <div class="item-category">Website Development</div>
          <h4 class="item-title">${escapeHtml(p.title)}</h4>
          <p class="item-desc">${escapeHtml(p.description)}</p>
          <div class="chip-row">
            ${(p.technologies || []).map((t) => `<span class="chip">${escapeHtml(t)}</span>`).join('')}
          </div>
          <div class="item-links">
            ${p.live_url ? `<a href="${escapeHtml(p.live_url)}" target="_blank" rel="noopener noreferrer"><i class="fa-solid fa-arrow-up-right-from-square"></i> Live Site</a>` : ''}
            ${p.github_url ? `<a href="${escapeHtml(p.github_url)}" target="_blank" rel="noopener noreferrer"><i class="fa-brands fa-github"></i> GitHub</a>` : ''}
          </div>
          <div class="item-actions">
            <div class="action-group">
              <button type="button" class="btn btn-outline btn-xs js-web-order" data-id="${p.id}" data-dir="-1" title="Move Up" ${idx === 0 ? 'disabled' : ''}>
                <i class="fa-solid fa-arrow-up"></i>
              </button>
              <button type="button" class="btn btn-outline btn-xs js-web-order" data-id="${p.id}" data-dir="1" title="Move Down" ${idx === filtered.length - 1 ? 'disabled' : ''}>
                <i class="fa-solid fa-arrow-down"></i>
              </button>
              <button type="button" class="btn btn-outline btn-xs js-web-toggle" data-id="${p.id}">
                <i class="fa-solid ${p.is_published ? 'fa-eye-slash' : 'fa-eye'}"></i>
                ${p.is_published ? 'Unpublish' : 'Publish'}
              </button>
            </div>
            <div class="action-group">
              <button type="button" class="btn btn-outline btn-xs js-web-edit" data-id="${p.id}">
                <i class="fa-solid fa-pen"></i> Edit
              </button>
              <button type="button" class="btn btn-danger btn-xs js-web-delete" data-id="${p.id}">
                <i class="fa-solid fa-trash"></i>
              </button>
            </div>
          </div>
        </div>
      </article>`
      )
      .join('');

    container.querySelectorAll('.js-web-edit').forEach((btn) =>
      btn.addEventListener('click', () => {
        const proj = state.websiteProjects.find((x) => x.id === Number(btn.dataset.id));
        if (proj) openWebsiteModal(proj);
      })
    );
    container.querySelectorAll('.js-web-delete').forEach((btn) =>
      btn.addEventListener('click', () => deleteWebsiteProject(Number(btn.dataset.id)))
    );
    container.querySelectorAll('.js-web-toggle').forEach((btn) =>
      btn.addEventListener('click', () => toggleWebsitePublish(Number(btn.dataset.id)))
    );
    container.querySelectorAll('.js-web-order').forEach((btn) =>
      btn.addEventListener('click', () => reorderWebsiteProject(Number(btn.dataset.id), Number(btn.dataset.dir)))
    );
  }

  document.getElementById('website-search').addEventListener('input', renderWebsiteProjects);
  document.getElementById('website-status-filter').addEventListener('change', renderWebsiteProjects);
  document.getElementById('add-website-btn').addEventListener('click', () => openWebsiteModal(null));

  function openWebsiteModal(project) {
    document.getElementById('website-modal-title').textContent = project
      ? 'Edit Website Project'
      : 'Add Website Project';
    document.getElementById('web-id').value = project ? project.id : '';
    document.getElementById('web-title').value = project ? project.title : '';
    document.getElementById('web-description').value = project ? project.description : '';
    document.getElementById('web-technologies').value = project ? (project.technologies || []).join(', ') : '';
    document.getElementById('web-features').value = project ? (project.features || []).join('\n') : '';
    document.getElementById('web-live-url').value = project ? project.live_url || '' : '';
    document.getElementById('web-github-url').value = project ? project.github_url || '' : '';
    document.getElementById('web-order').value = project ? project.display_order : state.websiteProjects.length + 1;
    document.getElementById('web-published').checked = project ? Boolean(project.is_published) : true;
    document.getElementById('web-thumbnail-file').value = '';

    const preview = document.getElementById('web-thumbnail-preview');
    if (project && project.thumbnail) {
      preview.innerHTML = `<img src="${escapeHtml(project.thumbnail)}" alt="Current thumbnail">`;
      preview.classList.remove('hidden');
    } else {
      preview.innerHTML = '';
      preview.classList.add('hidden');
    }
    openModal('website-modal');
  }

  document.getElementById('web-thumbnail-file').addEventListener('change', (e) => {
    const file = e.target.files[0];
    const preview = document.getElementById('web-thumbnail-preview');
    if (!file) return;
    const url = URL.createObjectURL(file);
    preview.innerHTML = `<img src="${url}" alt="Selected thumbnail preview">`;
    preview.classList.remove('hidden');
  });

  document.getElementById('website-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const submitBtn = document.getElementById('web-submit-btn');
    submitBtn.disabled = true;

    const id = document.getElementById('web-id').value;
    const formData = new FormData();
    formData.append('title', document.getElementById('web-title').value.trim());
    formData.append('description', document.getElementById('web-description').value.trim());
    formData.append('technologies', document.getElementById('web-technologies').value.trim());
    formData.append('features', document.getElementById('web-features').value.trim());
    formData.append('live_url', document.getElementById('web-live-url').value.trim());
    formData.append('github_url', document.getElementById('web-github-url').value.trim());
    formData.append('display_order', document.getElementById('web-order').value || '0');
    formData.append('is_published', document.getElementById('web-published').checked ? 'true' : 'false');

    const thumbFile = document.getElementById('web-thumbnail-file').files[0];
    if (thumbFile) {
      formData.append('thumbnail_file', thumbFile);
    }

    try {
      if (id) {
        await apiFetch(`/website-projects/${id}/`, { method: 'PUT', body: formData });
        showToast('Website project updated successfully.');
      } else {
        await apiFetch('/website-projects/', { method: 'POST', body: formData });
        showToast('Website project created successfully.');
      }
      closeModal('website-modal');
      await loadWebsiteProjects();
      loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    } finally {
      submitBtn.disabled = false;
    }
  });

  async function toggleWebsitePublish(id) {
    const proj = state.websiteProjects.find((x) => x.id === id);
    if (!proj) return;
    try {
      await apiFetch(`/website-projects/${id}/`, {
        method: 'PATCH',
        body: JSON.stringify({ is_published: !proj.is_published }),
      });
      showToast(proj.is_published ? 'Project unpublished.' : 'Project published to live portfolio.');
      await loadWebsiteProjects();
      loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function reorderWebsiteProject(id, delta) {
    const idx = state.websiteProjects.findIndex((x) => x.id === id);
    const swapIdx = idx + delta;
    if (idx < 0 || swapIdx < 0 || swapIdx >= state.websiteProjects.length) return;

    const list = [...state.websiteProjects];
    [list[idx], list[swapIdx]] = [list[swapIdx], list[idx]];
    const orderPayload = list.map((item, i) => ({ id: item.id, display_order: i + 1 }));

    try {
      await apiFetch('/website-projects/reorder/', {
        method: 'POST',
        body: JSON.stringify({ order: orderPayload }),
      });
      showToast('Website project order updated.');
      await loadWebsiteProjects();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function deleteWebsiteProject(id) {
    const proj = state.websiteProjects.find((x) => x.id === id);
    if (!proj) return;
    if (!window.confirm(`Delete website project "${proj.title}"? This cannot be undone.`)) return;
    try {
      await apiFetch(`/website-projects/${id}/`, { method: 'DELETE' });
      showToast('Website project deleted.');
      await loadWebsiteProjects();
      loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  // =========================================================================
  // 3. GRAPHIC DESIGN & POSTERS MANAGEMENT
  // =========================================================================
  async function loadGraphicDesigns() {
    const container = document.getElementById('graphic-list-container');
    container.innerHTML = '<div class="empty-state"><div class="spinner" style="margin:0 auto 1rem;"></div><p>Loading Graphic Design works...</p></div>';
    try {
      const data = await apiFetch('/graphic-designs/?scope=admin');
      state.graphicDesigns = data.designs || [];
      renderGraphicDesigns();
    } catch (err) {
      container.innerHTML = `<div class="empty-state"><p>${escapeHtml(err.message)}</p></div>`;
      showToast(err.message, true);
    }
  }

  function renderGraphicDesigns() {
    const container = document.getElementById('graphic-list-container');
    const q = (document.getElementById('graphic-search').value || '').toLowerCase().trim();
    const statusFilter = document.getElementById('graphic-status-filter').value;

    const filtered = state.graphicDesigns.filter((d) => {
      if (statusFilter === 'published' && !d.is_published) return false;
      if (statusFilter === 'draft' && d.is_published) return false;
      if (q && !`${d.title} ${d.description} ${d.category}`.toLowerCase().includes(q)) return false;
      return true;
    });

    if (!filtered.length) {
      container.innerHTML = `
        <div class="empty-state">
          <i class="fa-solid fa-palette"></i>
          <h4>No Graphic Design Works Found</h4>
          <p>Click "Add Graphic Design" to upload posters, branding works, and multi-image galleries.</p>
        </div>`;
      return;
    }

    container.innerHTML = filtered
      .map(
        (d, idx) => `
      <article class="item-card" data-graphic-id="${d.id}">
        <div class="item-thumb-wrap">
          ${
            d.cover_image
              ? `<img src="${escapeHtml(d.cover_image)}" alt="${escapeHtml(d.title)}" class="item-thumb">`
              : `<div class="thumb-placeholder"><i class="fa-solid fa-image"></i><span>No cover image</span></div>`
          }
          <span class="status-pill ${d.is_published ? 'status-published' : 'status-draft'}">
            ${d.is_published ? 'Published' : 'Unpublished'}
          </span>
          <span class="order-pill">Order #${d.display_order}</span>
        </div>
        <div class="item-body">
          <div class="item-category">${escapeHtml(d.category)} &bull; ${d.image_count} image${d.image_count === 1 ? '' : 's'}</div>
          <h4 class="item-title">${escapeHtml(d.title)}</h4>
          <p class="item-desc">${escapeHtml(d.description || 'No description provided.')}</p>
          <div class="item-actions">
            <div class="action-group">
              <button type="button" class="btn btn-outline btn-xs js-gfx-order" data-id="${d.id}" data-dir="-1" title="Move Up" ${idx === 0 ? 'disabled' : ''}>
                <i class="fa-solid fa-arrow-up"></i>
              </button>
              <button type="button" class="btn btn-outline btn-xs js-gfx-order" data-id="${d.id}" data-dir="1" title="Move Down" ${idx === filtered.length - 1 ? 'disabled' : ''}>
                <i class="fa-solid fa-arrow-down"></i>
              </button>
              <button type="button" class="btn btn-outline btn-xs js-gfx-toggle" data-id="${d.id}">
                <i class="fa-solid ${d.is_published ? 'fa-eye-slash' : 'fa-eye'}"></i>
                ${d.is_published ? 'Unpublish' : 'Publish'}
              </button>
            </div>
            <div class="action-group">
              <button type="button" class="btn btn-outline btn-xs js-gfx-edit" data-id="${d.id}">
                <i class="fa-solid fa-pen"></i> Edit
              </button>
              <button type="button" class="btn btn-danger btn-xs js-gfx-delete" data-id="${d.id}">
                <i class="fa-solid fa-trash"></i>
              </button>
            </div>
          </div>
        </div>
      </article>`
      )
      .join('');

    container.querySelectorAll('.js-gfx-edit').forEach((btn) =>
      btn.addEventListener('click', () => {
        const design = state.graphicDesigns.find((x) => x.id === Number(btn.dataset.id));
        if (design) openGraphicModal(design);
      })
    );
    container.querySelectorAll('.js-gfx-delete').forEach((btn) =>
      btn.addEventListener('click', () => deleteGraphicDesign(Number(btn.dataset.id)))
    );
    container.querySelectorAll('.js-gfx-toggle').forEach((btn) =>
      btn.addEventListener('click', () => toggleGraphicPublish(Number(btn.dataset.id)))
    );
    container.querySelectorAll('.js-gfx-order').forEach((btn) =>
      btn.addEventListener('click', () => reorderGraphicDesign(Number(btn.dataset.id), Number(btn.dataset.dir)))
    );
  }

  document.getElementById('graphic-search').addEventListener('input', renderGraphicDesigns);
  document.getElementById('graphic-status-filter').addEventListener('change', renderGraphicDesigns);
  document.getElementById('add-graphic-btn').addEventListener('click', () => openGraphicModal(null));

  function renderExistingGalleryImages(design) {
    const wrap = document.getElementById('gfx-existing-gallery');
    const grid = document.getElementById('gfx-existing-gallery-grid');
    const imgs = (design && design.gallery_images) || [];
    if (!imgs.length) {
      wrap.classList.add('hidden');
      grid.innerHTML = '';
      return;
    }
    wrap.classList.remove('hidden');
    grid.innerHTML = imgs
      .map(
        (img) => `
      <div class="gallery-thumb-box">
        <img src="${escapeHtml(img.image_path)}" alt="Gallery poster">
        <button type="button" class="gallery-remove-btn js-del-gallery-img" data-design-id="${design.id}" data-image-id="${img.id}" title="Remove image">
          <i class="fa-solid fa-xmark"></i>
        </button>
      </div>`
      )
      .join('');

    grid.querySelectorAll('.js-del-gallery-img').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const designId = Number(btn.dataset.designId);
        const imageId = Number(btn.dataset.imageId);
        try {
          await apiFetch(`/graphic-designs/${designId}/images/${imageId}/`, { method: 'DELETE' });
          showToast('Gallery image removed.');
          const refreshed = await apiFetch(`/graphic-designs/${designId}/`);
          renderExistingGalleryImages(refreshed);
          await loadGraphicDesigns();
          loadDashboard();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  function openGraphicModal(design) {
    document.getElementById('graphic-modal-title').textContent = design
      ? 'Edit Graphic Design'
      : 'Add Graphic Design';
    document.getElementById('gfx-id').value = design ? design.id : '';
    document.getElementById('gfx-title').value = design ? design.title : '';
    document.getElementById('gfx-category').value = design ? design.category : 'Poster Design';
    document.getElementById('gfx-description').value = design ? design.description || '' : '';
    document.getElementById('gfx-order').value = design ? design.display_order : state.graphicDesigns.length + 1;
    document.getElementById('gfx-published').checked = design ? Boolean(design.is_published) : true;
    document.getElementById('gfx-cover-file').value = '';
    document.getElementById('gfx-gallery-files').value = '';
    document.getElementById('gfx-new-gallery-previews').innerHTML = '';

    const coverPreview = document.getElementById('gfx-cover-preview');
    if (design && design.cover_image) {
      coverPreview.innerHTML = `<img src="${escapeHtml(design.cover_image)}" alt="Current cover">`;
      coverPreview.classList.remove('hidden');
    } else {
      coverPreview.innerHTML = '';
      coverPreview.classList.add('hidden');
    }

    renderExistingGalleryImages(design);
    openModal('graphic-modal');
  }

  document.getElementById('gfx-cover-file').addEventListener('change', (e) => {
    const file = e.target.files[0];
    const preview = document.getElementById('gfx-cover-preview');
    if (!file) return;
    preview.innerHTML = `<img src="${URL.createObjectURL(file)}" alt="Cover preview">`;
    preview.classList.remove('hidden');
  });

  document.getElementById('gfx-gallery-files').addEventListener('change', (e) => {
    const files = Array.from(e.target.files || []);
    const box = document.getElementById('gfx-new-gallery-previews');
    box.innerHTML = files
      .map(
        (file) => `
      <div class="gallery-thumb-box">
        <img src="${URL.createObjectURL(file)}" alt="${escapeHtml(file.name)}">
      </div>`
      )
      .join('');
  });

  document.getElementById('graphic-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const submitBtn = document.getElementById('gfx-submit-btn');
    submitBtn.disabled = true;

    const id = document.getElementById('gfx-id').value;
    const formData = new FormData();
    formData.append('title', document.getElementById('gfx-title').value.trim());
    formData.append('category', document.getElementById('gfx-category').value.trim() || 'Poster Design');
    formData.append('description', document.getElementById('gfx-description').value.trim());
    formData.append('display_order', document.getElementById('gfx-order').value || '0');
    formData.append('is_published', document.getElementById('gfx-published').checked ? 'true' : 'false');

    const coverFile = document.getElementById('gfx-cover-file').files[0];
    if (coverFile) {
      formData.append('cover_image_file', coverFile);
    }

    const galleryFiles = Array.from(document.getElementById('gfx-gallery-files').files || []);
    galleryFiles.forEach((f) => formData.append('gallery_images', f));

    try {
      if (id) {
        await apiFetch(`/graphic-designs/${id}/`, { method: 'PUT', body: formData });
        showToast('Graphic design updated successfully.');
      } else {
        await apiFetch('/graphic-designs/', { method: 'POST', body: formData });
        showToast('Graphic design uploaded & saved.');
      }
      closeModal('graphic-modal');
      await loadGraphicDesigns();
      loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    } finally {
      submitBtn.disabled = false;
    }
  });

  async function toggleGraphicPublish(id) {
    const design = state.graphicDesigns.find((x) => x.id === id);
    if (!design) return;
    try {
      await apiFetch(`/graphic-designs/${id}/`, {
        method: 'PATCH',
        body: JSON.stringify({ is_published: !design.is_published }),
      });
      showToast(design.is_published ? 'Design unpublished.' : 'Design published to live portfolio.');
      await loadGraphicDesigns();
      loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function reorderGraphicDesign(id, delta) {
    const idx = state.graphicDesigns.findIndex((x) => x.id === id);
    const swapIdx = idx + delta;
    if (idx < 0 || swapIdx < 0 || swapIdx >= state.graphicDesigns.length) return;

    const list = [...state.graphicDesigns];
    [list[idx], list[swapIdx]] = [list[swapIdx], list[idx]];
    const orderPayload = list.map((item, i) => ({ id: item.id, display_order: i + 1 }));

    try {
      await apiFetch('/graphic-designs/reorder/', {
        method: 'POST',
        body: JSON.stringify({ order: orderPayload }),
      });
      showToast('Graphic design order updated.');
      await loadGraphicDesigns();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function deleteGraphicDesign(id) {
    const design = state.graphicDesigns.find((x) => x.id === id);
    if (!design) return;
    if (!window.confirm(`Delete graphic design "${design.title}" and all its uploaded gallery images?`)) return;
    try {
      await apiFetch(`/graphic-designs/${id}/`, { method: 'DELETE' });
      showToast('Graphic design deleted.');
      await loadGraphicDesigns();
      loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  // =========================================================================
  // 4. MEDIA LIBRARY
  // =========================================================================
  async function loadMediaLibrary() {
    const grid = document.getElementById('media-grid-container');
    grid.innerHTML = '<div class="empty-state"><div class="spinner" style="margin:0 auto 1rem;"></div><p>Loading uploaded media...</p></div>';
    try {
      const data = await apiFetch('/admin/media/');
      state.mediaItems = data.media || [];
      renderMediaLibrary();
    } catch (err) {
      grid.innerHTML = `<div class="empty-state"><p>${escapeHtml(err.message)}</p></div>`;
      showToast(err.message, true);
    }
  }

  function renderMediaLibrary() {
    const grid = document.getElementById('media-grid-container');
    const folder = document.getElementById('media-folder-filter').value;
    const filtered = state.mediaItems.filter((m) => folder === 'all' || m.folder === folder);

    if (!filtered.length) {
      grid.innerHTML = `
        <div class="empty-state">
          <i class="fa-solid fa-images"></i>
          <h4>No Uploaded Media Files Yet</h4>
          <p>Upload thumbnails, covers, or posters using the button above or inside any project form.</p>
        </div>`;
      return;
    }

    grid.innerHTML = filtered
      .map(
        (m) => `
      <div class="media-card">
        <img src="${escapeHtml(m.url)}" alt="${escapeHtml(m.name)}" class="media-thumb" loading="lazy">
        <div class="media-info">
          <div class="media-name" title="${escapeHtml(m.name)}">${escapeHtml(m.name)}</div>
          <div class="media-meta">${escapeHtml(m.dimensions || 'Image')} &bull; ${formatBytes(m.size_bytes)}</div>
          <div class="media-meta">${escapeHtml(m.folder)} &bull; ${m.in_use ? 'In Use' : 'Unused'}</div>
          <div class="media-actions">
            <button type="button" class="btn btn-outline btn-xs js-media-copy" data-url="${escapeHtml(m.url)}">
              <i class="fa-solid fa-copy"></i> Copy URL
            </button>
            <button type="button" class="btn btn-danger btn-xs js-media-del" data-url="${escapeHtml(m.url)}">
              <i class="fa-solid fa-trash"></i>
            </button>
          </div>
        </div>
      </div>`
      )
      .join('');

    grid.querySelectorAll('.js-media-copy').forEach((btn) => {
      btn.addEventListener('click', () => {
        navigator.clipboard?.writeText(btn.dataset.url);
        showToast('Image URL copied to clipboard.');
      });
    });

    grid.querySelectorAll('.js-media-del').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (!window.confirm('Delete this uploaded image file from disk?')) return;
        try {
          await apiFetch('/admin/media/', {
            method: 'DELETE',
            body: JSON.stringify({ url: btn.dataset.url }),
          });
          showToast('Media file deleted.');
          await loadMediaLibrary();
          loadDashboard();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  document.getElementById('media-folder-filter').addEventListener('change', renderMediaLibrary);
  document.getElementById('media-direct-upload').addEventListener('change', async (e) => {
    const files = Array.from(e.target.files || []);
    if (!files.length) return;
    const formData = new FormData();
    formData.append('folder', document.getElementById('media-upload-folder').value);
    files.forEach((f) => formData.append('files', f));
    try {
      await apiFetch('/admin/media/', { method: 'POST', body: formData });
      showToast(`Uploaded ${files.length} image(s) successfully.`);
      e.target.value = '';
      await loadMediaLibrary();
      loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // =========================================================================
  // 5. SITE SETTINGS
  // =========================================================================
  async function loadSiteSettings() {
    try {
      const s = await apiFetch('/site-settings/');
      state.settings = s;
      document.getElementById('set-site-name').value = s.site_name || '';
      document.getElementById('set-tagline').value = s.tagline || '';
      document.getElementById('set-hero-bio').value = s.hero_bio || '';
      document.getElementById('set-email').value = s.contact_email || '';
      document.getElementById('set-location').value = s.location || '';
      document.getElementById('set-availability').value = s.availability || '';
      document.getElementById('set-github').value = s.github_url || '';
      document.getElementById('set-linkedin').value = s.linkedin_url || '';
      document.getElementById('set-instagram').value = s.instagram_url || '';
    } catch (err) {
      showToast(err.message, true);
    }
  }

  document.getElementById('settings-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const saveBtn = document.getElementById('save-settings-btn');
    saveBtn.disabled = true;
    try {
      const payload = {
        site_name: document.getElementById('set-site-name').value.trim(),
        tagline: document.getElementById('set-tagline').value.trim(),
        hero_bio: document.getElementById('set-hero-bio').value.trim(),
        contact_email: document.getElementById('set-email').value.trim(),
        location: document.getElementById('set-location').value.trim(),
        availability: document.getElementById('set-availability').value.trim(),
        github_url: document.getElementById('set-github').value.trim(),
        linkedin_url: document.getElementById('set-linkedin').value.trim(),
        instagram_url: document.getElementById('set-instagram').value.trim(),
      };
      await apiFetch('/site-settings/', { method: 'PUT', body: JSON.stringify(payload) });
      showToast('Site settings saved successfully.');
      loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    } finally {
      saveBtn.disabled = false;
    }
  });

  // Boot
  checkSession();
})();
