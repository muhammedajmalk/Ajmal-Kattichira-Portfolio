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
    uploadConfig: null,
    posterQueue: [],
    isUploadingPosters: false,
    webThumbCompression: null,
  };

  const ALLOWED_IMAGE_EXTENSIONS = ['.jpg', '.jpeg', '.png', '.webp', '.avif'];
  const ALLOWED_IMAGE_MIMES = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.avif': 'image/avif',
  };
  const MULTIPART_THRESHOLD_BYTES = 5 * 1024 * 1024;
  const DEFAULT_MAX_UPLOAD_BYTES = 50 * 1024 * 1024;
  let queueSeq = 0;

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
        data.error ||
        data.message ||
        (typeof data === 'object' ? Object.values(data).flat().join(' ') : '') ||
        `Request failed (${res.status})`;
      throw new Error(firstErr);
    }
    return data;
  }

  // =========================================================================
  // DIRECT VERCEL BLOB CLIENT UPLOAD HELPERS (Bypasses 4.5 MB Serverless Limit)
  // =========================================================================
  function getFileExtension(filename) {
    const clean = String(filename || '').trim();
    const idx = clean.lastIndexOf('.');
    return idx >= 0 ? clean.slice(idx).toLowerCase() : '';
  }

  function resolveImageMime(file) {
    const ext = getFileExtension(file?.name);
    if (file?.type && Object.values(ALLOWED_IMAGE_MIMES).includes(file.type.toLowerCase())) {
      return file.type.toLowerCase();
    }
    return ALLOWED_IMAGE_MIMES[ext] || '';
  }

  function sanitizeBlobStem(filename) {
    const clean = String(filename || 'poster');
    const idx = clean.lastIndexOf('.');
    const base = idx >= 0 ? clean.slice(0, idx) : clean;
    const stem = base.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    return (stem || 'poster').slice(0, 50);
  }

  function readImageDimensions(objectUrl) {
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => resolve({ width: img.naturalWidth || null, height: img.naturalHeight || null });
      img.onerror = () => resolve({ width: null, height: null });
      img.src = objectUrl;
    });
  }

  async function fetchUploadAuthConfig(folder = 'graphic_gallery') {
    const auth = await apiFetch('/admin/blob-upload-auth/', {
      method: 'POST',
      body: JSON.stringify({ folder }),
    });
    state.uploadConfig = auth;
    return auth;
  }

  function validateClientImageFile(file, maxBytes) {
    if (!file) return 'No file selected.';
    const ext = getFileExtension(file.name);
    if (!ALLOWED_IMAGE_EXTENSIONS.includes(ext)) {
      return `Unsupported format "${ext || 'unknown'}". Allowed: JPG, JPEG, PNG, WebP, AVIF.`;
    }
    const mime = resolveImageMime(file);
    if (!mime) {
      return 'Unrecognized image MIME type. Allowed: JPG, JPEG, PNG, WebP, AVIF.';
    }
    if (file.size <= 0) {
      return 'File is empty (0 bytes).';
    }
    const limit = maxBytes || state.uploadConfig?.max_file_size_bytes || DEFAULT_MAX_UPLOAD_BYTES;
    if (file.size > limit) {
      const limitMb = Math.round((limit / (1024 * 1024)) * 10) / 10;
      return `File (${formatBytes(file.size)}) exceeds the ${limitMb} MB upload limit.`;
    }
    return null;
  }

  function xhrUploadFormData(endpoint, formData, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${API}${endpoint}`, true);
      xhr.withCredentials = true;

      xhr.upload.onprogress = (evt) => {
        if (evt.lengthComputable && typeof onProgress === 'function') {
          const pct = Math.min(99, Math.round((evt.loaded / evt.total) * 100));
          onProgress(pct);
        }
      };

      xhr.onload = () => {
        let data = {};
        try {
          data = JSON.parse(xhr.responseText || '{}');
        } catch {
          data = {};
        }
        if (xhr.status === 401) {
          showLoginView();
          reject(new Error('Your session expired. Please sign in again.'));
          return;
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          if (typeof onProgress === 'function') onProgress(100);
          resolve(data);
          return;
        }
        if (xhr.status === 413) {
          reject(
            new Error(
              'HTTP 413 Request Entity Too Large: Server-proxied uploads are limited to 4.5 MB on Vercel. Configure BLOB_READ_WRITE_TOKEN on the server so posters upload directly from your browser to Vercel Blob.'
            )
          );
          return;
        }
        const msg =
          data.detail ||
          data.error ||
          data.message ||
          (typeof data === 'object' ? Object.values(data).flat().join(' ') : '') ||
          `Upload failed (HTTP ${xhr.status})`;
        reject(new Error(msg));
      };

      xhr.onerror = () => reject(new Error('Network error while uploading image. Please retry.'));
      xhr.onabort = () => reject(new Error('Upload was cancelled.'));
      xhr.send(formData);
    });
  }

  /**
   * Uploads a single file directly to Vercel Blob via `@vercel/blob/client` `upload()`
   * when Vercel Blob is active. Supports descriptive SEO filenames via `seoFilenameBase`.
   */
  async function uploadFileToVercelBlob(file, { folder, width = null, height = null, seoFilenameBase = '', onProgress }) {
    const auth = await fetchUploadAuthConfig(folder);
    const validationErr = validateClientImageFile(file, auth.max_file_size_bytes);
    if (validationErr) {
      throw new Error(validationErr);
    }

    if (auth.mode === 'misconfigured') {
      throw new Error(
        auth.detail ||
          'Direct Vercel Blob uploads require BLOB_READ_WRITE_TOKEN configured on the server.'
      );
    }

    if (auth.mode !== 'vercel_blob') {
      return { mode: 'local_direct', auth };
    }

    const blobSdk = window.VercelBlobClient;
    if (!blobSdk || typeof blobSdk.upload !== 'function') {
      throw new Error('Vercel Blob client SDK failed to load. Please refresh the page and retry.');
    }

    const folderPrefix = (auth.folders && auth.folders[folder]) || 'uploads/graphic_designs/gallery';
    const ext = getFileExtension(file.name);
    const mime = resolveImageMime(file);
    const stemSource = seoFilenameBase ? `${seoFilenameBase}${ext}` : file.name;
    const pathname = `${folderPrefix}/${sanitizeBlobStem(stemSource)}${ext}`;

    let blob;
    try {
      blob = await blobSdk.upload(pathname, file, {
        access: 'public',
        handleUploadUrl: auth.handle_upload_url || '/api/blob-upload',
        contentType: mime,
        multipart: file.size >= MULTIPART_THRESHOLD_BYTES,
        headers: auth.grant_token ? { 'X-Admin-Upload-Grant': auth.grant_token } : undefined,
        clientPayload: JSON.stringify({
          folder,
          fileSize: file.size,
          contentType: mime,
          originalName: file.name,
          width,
          height,
        }),
        onUploadProgress: (progressEvt) => {
          if (typeof onProgress === 'function' && progressEvt) {
            const pct = Number.isFinite(progressEvt.percentage)
              ? Math.min(99, Math.round(progressEvt.percentage))
              : 0;
            onProgress(pct);
          }
        },
      });
    } catch (sdkErr) {
      const rawMsg = sdkErr?.message || String(sdkErr);
      if (/retrieve the client token/i.test(rawMsg)) {
        throw new Error(
          'Unable to obtain a Vercel Blob upload token from /api/blob-upload. Check your Admin login session and server BLOB_READ_WRITE_TOKEN.'
        );
      }
      throw new Error(rawMsg);
    }

    if (typeof onProgress === 'function') onProgress(100);
    return {
      mode: 'vercel_blob',
      auth,
      blob,
      mime,
      width,
      height,
    };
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
    const picker = document.getElementById('graphic-bulk-upload-input');
    if (picker) picker.click();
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
      } else {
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
      }

      loadContactInquiries();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function loadContactInquiries() {
    const listEl = document.getElementById('contact-inquiries-list');
    const countNote = document.getElementById('inquiries-count-note');
    if (!listEl) return;
    try {
      const data = await apiFetch('/admin/inquiries/');
      const items = data.inquiries || [];
      if (countNote) countNote.textContent = `${items.length} inquir${items.length === 1 ? 'y' : 'ies'}`;
      if (!items.length) {
        listEl.innerHTML = '<div class="empty-state-inline">No contact inquiries yet.</div>';
        return;
      }
      listEl.innerHTML = items
        .map(
          (inq) => `
        <div class="activity-item">
          <div>
            <div class="activity-main">
              <strong>${escapeHtml(inq.full_name)}</strong> &mdash; <em>${escapeHtml(inq.subject)}</em>
            </div>
            <div class="activity-meta"><i class="fa-solid fa-phone"></i> ${escapeHtml(inq.contact_number)}</div>
          </div>
          <div class="action-group">
            <span class="activity-time">${escapeHtml(formatRelativeDate(inq.created_at))}</span>
            <button type="button" class="btn btn-danger btn-xs js-del-inquiry" data-id="${inq.id}" title="Delete Inquiry">
              <i class="fa-solid fa-trash"></i>
            </button>
          </div>
        </div>`
        )
        .join('');

      listEl.querySelectorAll('.js-del-inquiry').forEach((btn) => {
        btn.addEventListener('click', async () => {
          if (!window.confirm('Delete this contact inquiry?')) return;
          try {
            await apiFetch(`/admin/inquiries/${Number(btn.dataset.id)}/`, { method: 'DELETE' });
            showToast('Inquiry deleted.');
            loadContactInquiries();
          } catch (err) {
            showToast(err.message, true);
          }
        });
      });
    } catch {
      listEl.innerHTML = '<div class="empty-state-inline">Unable to load inquiries.</div>';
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
    clearWebsiteThumbCompression();

    const preview = document.getElementById('web-thumbnail-preview');
    preview.classList.remove('is-wide');
    if (project && project.thumbnail) {
      preview.innerHTML = `<img src="${escapeHtml(project.thumbnail)}" alt="Current thumbnail">`;
      preview.classList.remove('hidden');
    } else {
      preview.innerHTML = '';
      preview.classList.add('hidden');
    }
    openModal('website-modal');
  }

  function clearWebsiteThumbCompression() {
    if (state.webThumbCompression) {
      if (state.webThumbCompression.originalUrl) URL.revokeObjectURL(state.webThumbCompression.originalUrl);
      if (state.webThumbCompression.compressedUrl) URL.revokeObjectURL(state.webThumbCompression.compressedUrl);
      state.webThumbCompression = null;
    }
  }

  document.getElementById('web-thumbnail-file').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    const preview = document.getElementById('web-thumbnail-preview');
    clearWebsiteThumbCompression();
    if (!file) {
      preview.innerHTML = '';
      preview.classList.add('hidden');
      return;
    }

    const originalUrl = URL.createObjectURL(file);
    const compressor = window.PortfolioImageCompressor;
    preview.classList.add('is-wide');
    preview.classList.remove('hidden');

    if (compressor && file.size > compressor.ONE_MB) {
      preview.innerHTML = `
        <div class="compression-stats-box">
          <i class="fa-solid fa-spinner fa-spin"></i> Compressing thumbnail (${formatBytes(file.size)}) to &le; 1 MB WebP...
        </div>`;
      const result = await compressor.compressImageFile(file, {
        seoFilenameBase: (document.getElementById('web-title')?.value || '').trim() || file.name,
      });
      const compressedUrl = result.compressed ? URL.createObjectURL(result.file) : null;
      state.webThumbCompression = {
        originalFile: file,
        uploadFile: result.file || file,
        originalUrl,
        compressedUrl,
        result,
      };
      if (result.compressed && compressedUrl) {
        preview.innerHTML = `
          <div class="compression-stats-box">
            <div class="compression-stats-row">
              <span>${formatBytes(result.originalSize)} &rarr; <strong>${formatBytes(result.compressedSize)}</strong></span>
              <span class="compression-pill">-${result.savedPercent}% WebP</span>
            </div>
            <div>${result.width}&times;${result.height}px &bull; Quality ${Math.round((result.quality || 0.9) * 100)}%</div>
          </div>
          <div class="thumb-compare-grid">
            <div class="thumb-compare-pane">
              <div class="thumb-compare-label"><span>Original</span><span>${formatBytes(result.originalSize)}</span></div>
              <img src="${originalUrl}" alt="Original thumbnail preview">
            </div>
            <div class="thumb-compare-pane">
              <div class="thumb-compare-label"><span>Compressed</span><span>${formatBytes(result.compressedSize)}</span></div>
              <img src="${compressedUrl}" alt="Compressed thumbnail preview">
            </div>
          </div>`;
      } else {
        const note = result.fallbackToOriginal
          ? `Compression skipped (${escapeHtml(result.error)}) — original image preserved.`
          : `Original image kept (${formatBytes(file.size)}).`;
        preview.innerHTML = `
          <div class="compression-stats-box ${result.fallbackToOriginal ? 'is-warn' : 'is-skipped'}">${note}</div>
          <div class="single-preview" style="margin-top:0.5rem;"><img src="${originalUrl}" alt="Selected thumbnail preview"></div>`;
      }
    } else {
      state.webThumbCompression = {
        originalFile: file,
        uploadFile: file,
        originalUrl,
        compressedUrl: null,
        result: null,
      };
      preview.innerHTML = `
        <div class="compression-stats-box is-skipped">Original kept (${formatBytes(file.size)} &le; 1 MB — no compression needed)</div>
        <div class="single-preview" style="margin-top:0.5rem;"><img src="${originalUrl}" alt="Selected thumbnail preview"></div>`;
    }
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

    const rawThumbFile = document.getElementById('web-thumbnail-file').files[0];
    const thumbFile =
      state.webThumbCompression && state.webThumbCompression.originalFile === rawThumbFile
        ? state.webThumbCompression.uploadFile
        : rawThumbFile;

    try {
      if (thumbFile) {
        const directRes = await uploadFileToVercelBlob(thumbFile, {
          folder: 'website_projects',
          seoFilenameBase: document.getElementById('web-title').value.trim() || thumbFile.name,
          onProgress: (pct) => {
            submitBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Uploading Thumbnail (${pct}%)...`;
          },
        });
        if (directRes.mode === 'vercel_blob' && directRes.blob?.url) {
          formData.append('thumbnail', directRes.blob.url);
        } else {
          formData.append('thumbnail_file', thumbFile);
        }
      }

      if (id) {
        await apiFetch(`/website-projects/${id}/`, { method: 'PUT', body: formData });
        showToast('Website project updated successfully.');
      } else {
        await apiFetch('/website-projects/', { method: 'POST', body: formData });
        showToast('Website project created successfully.');
      }
      clearWebsiteThumbCompression();
      closeModal('website-modal');
      await loadWebsiteProjects();
      loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    } finally {
      submitBtn.disabled = false;
      submitBtn.innerHTML = '<i class="fa-solid fa-floppy-disk"></i> Save Website Project';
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
  // 3. GRAPHIC DESIGN — IMAGE-ONLY POSTER GALLERY MANAGEMENT
  // =========================================================================
  async function loadGraphicDesigns() {
    const container = document.getElementById('graphic-list-container');
    container.innerHTML = '<div class="empty-state"><div class="spinner" style="margin:0 auto 1rem;"></div><p>Loading poster gallery...</p></div>';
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
    const statusFilter = document.getElementById('graphic-status-filter').value;
    const countEl = document.getElementById('graphic-gallery-count');

    const filtered = state.graphicDesigns.filter((d) => {
      if (statusFilter === 'published' && !d.is_published) return false;
      if (statusFilter === 'draft' && d.is_published) return false;
      return true;
    });

    if (countEl) {
      countEl.textContent = `${filtered.length} poster${filtered.length === 1 ? '' : 's'}`;
    }

    if (!filtered.length) {
      container.innerHTML = `
        <div class="empty-state">
          <i class="fa-solid fa-images"></i>
          <h4>No Posters Uploaded Yet</h4>
          <p>Use "Upload Poster Images" above to upload one or multiple posters directly to the gallery.</p>
        </div>`;
      return;
    }

    container.innerHTML = filtered
      .map((d, idx) => {
        const previewSrc = d.cover_image || (d.gallery_images && d.gallery_images[0] ? d.gallery_images[0].image_path : '');
        return `
      <div class="media-card" data-graphic-id="${d.id}">
        <div class="poster-admin-thumb-wrap">
          ${
            previewSrc
              ? `<img src="${escapeHtml(previewSrc)}" alt="${escapeHtml(d.alt_text || d.title || 'Graphic design poster')}" class="poster-admin-thumb" loading="lazy">`
              : `<div class="thumb-placeholder"><i class="fa-solid fa-image"></i><span>No image</span></div>`
          }
          <span class="status-pill ${d.is_published ? 'status-published' : 'status-draft'}">
            ${d.is_published ? 'Visible' : 'Hidden'}
          </span>
          <span class="order-pill">#${idx + 1}</span>
        </div>
        <div class="media-info">
          <div class="media-name" title="${escapeHtml(d.title || 'Poster')}">${escapeHtml(d.title || 'Poster')}</div>
          <div class="media-meta">${escapeHtml(d.category || 'Poster Design')}${d.image_width && d.image_height ? ` &bull; ${d.image_width}×${d.image_height}` : ''}</div>
          <div class="media-actions" style="justify-content: space-between; margin-top: 0.25rem; flex-wrap: wrap;">
            <div class="action-group">
              <button type="button" class="btn btn-outline btn-xs js-gfx-order" data-id="${d.id}" data-dir="-1" title="Move Up" ${idx === 0 ? 'disabled' : ''}>
                <i class="fa-solid fa-arrow-up"></i>
              </button>
              <button type="button" class="btn btn-outline btn-xs js-gfx-order" data-id="${d.id}" data-dir="1" title="Move Down" ${idx === filtered.length - 1 ? 'disabled' : ''}>
                <i class="fa-solid fa-arrow-down"></i>
              </button>
              <button type="button" class="btn btn-outline btn-xs js-gfx-toggle" data-id="${d.id}" title="${d.is_published ? 'Hide from portfolio' : 'Show on portfolio'}">
                <i class="fa-solid ${d.is_published ? 'fa-eye-slash' : 'fa-eye'}"></i>
              </button>
              <button type="button" class="btn btn-outline btn-xs js-gfx-seo-edit" data-id="${d.id}" title="Edit SEO Title, Alt Text & Description">
                <i class="fa-solid fa-magnifying-glass-chart"></i> SEO
              </button>
              ${
                d.slug && d.is_published
                  ? `<a href="/posters/${escapeHtml(d.slug)}/" target="_blank" rel="noopener noreferrer" class="btn btn-outline btn-xs" title="Open Public SEO Page">
                       <i class="fa-solid fa-arrow-up-right-from-square"></i>
                     </a>`
                  : ''
              }
            </div>
            <button type="button" class="btn btn-danger btn-xs js-gfx-delete" data-id="${d.id}" title="Delete Poster">
              <i class="fa-solid fa-trash"></i>
            </button>
          </div>
        </div>
      </div>`;
      })
      .join('');

    container.querySelectorAll('.js-gfx-delete').forEach((btn) =>
      btn.addEventListener('click', () => deleteGraphicDesign(Number(btn.dataset.id)))
    );
    container.querySelectorAll('.js-gfx-toggle').forEach((btn) =>
      btn.addEventListener('click', () => toggleGraphicPublish(Number(btn.dataset.id)))
    );
    container.querySelectorAll('.js-gfx-order').forEach((btn) =>
      btn.addEventListener('click', () => reorderGraphicDesign(Number(btn.dataset.id), Number(btn.dataset.dir)))
    );
    container.querySelectorAll('.js-gfx-seo-edit').forEach((btn) =>
      btn.addEventListener('click', () => {
        const poster = state.graphicDesigns.find((x) => x.id === Number(btn.dataset.id));
        if (poster) openPosterSeoModal(poster);
      })
    );
  }

  function humanizePosterFilename(filename) {
    const clean = String(filename || '').replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').replace(/\s+/g, ' ').trim();
    if (!clean) return 'Graphic Design Poster';
    return clean
      .split(' ')
      .map((w) => (w.length <= 4 && w === w.toUpperCase() ? w : w.charAt(0).toUpperCase() + w.slice(1)))
      .join(' ')
      .slice(0, 120);
  }

  function updateSeoModalPreview() {
    const titleInput = (document.getElementById('seo-poster-title')?.value || '').trim() || 'Graphic Design Poster';
    const catInput = (document.getElementById('seo-poster-category')?.value || '').trim() || 'Poster Design';
    const descInput = (document.getElementById('seo-poster-desc')?.value || '').trim();
    const slugInput = (document.getElementById('seo-poster-slug')?.value || '').trim() || sanitizeBlobStem(titleInput);

    const urlEl = document.getElementById('seo-preview-url');
    const titleEl = document.getElementById('seo-preview-title');
    const descEl = document.getElementById('seo-preview-desc');
    const linkEl = document.getElementById('seo-open-public-link');

    if (urlEl) urlEl.textContent = `https://ajmalkattichira.in/posters/${slugInput}/`;
    if (titleEl) titleEl.textContent = `${titleInput} | ${catInput} — Ajmal Kattichira`;
    if (descEl) {
      descEl.textContent =
        descInput ||
        `Explore "${titleInput}", a custom ${catInput.toLowerCase()} created by Ajmal Kattichira (ZYNEX Advertising) in Nilambur, Malappuram, Kerala.`;
    }
    if (linkEl) linkEl.href = `/posters/${encodeURIComponent(slugInput)}/`;
  }

  function openPosterSeoModal(poster) {
    document.getElementById('seo-poster-id').value = poster.id;
    document.getElementById('seo-poster-title').value = poster.title || '';
    document.getElementById('seo-poster-category').value = poster.category || 'Poster Design';
    document.getElementById('seo-poster-alt').value = poster.alt_text || '';
    document.getElementById('seo-poster-desc').value = poster.seo_description || poster.description || '';
    document.getElementById('seo-poster-slug').value = poster.slug || '';
    updateSeoModalPreview();
    openModal('poster-seo-modal');
  }

  ['seo-poster-title', 'seo-poster-category', 'seo-poster-desc', 'seo-poster-slug'].forEach((id) => {
    const input = document.getElementById(id);
    if (input) input.addEventListener('input', updateSeoModalPreview);
  });

  const posterSeoForm = document.getElementById('poster-seo-form');
  if (posterSeoForm) {
    posterSeoForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const saveBtn = document.getElementById('seo-poster-save-btn');
      const id = document.getElementById('seo-poster-id').value;
      if (!id) return;
      saveBtn.disabled = true;
      try {
        await apiFetch(`/graphic-designs/${id}/`, {
          method: 'PATCH',
          body: JSON.stringify({
            title: document.getElementById('seo-poster-title').value.trim(),
            category: document.getElementById('seo-poster-category').value.trim(),
            alt_text: document.getElementById('seo-poster-alt').value.trim(),
            seo_description: document.getElementById('seo-poster-desc').value.trim(),
            description: document.getElementById('seo-poster-desc').value.trim(),
            slug: document.getElementById('seo-poster-slug').value.trim(),
          }),
        });
        showToast('Poster SEO metadata updated! Sitemap & Google Image tags synced.');
        closeModal('poster-seo-modal');
        await loadGraphicDesigns();
      } catch (err) {
        showToast(err.message, true);
      } finally {
        saveBtn.disabled = false;
      }
    });
  }

  /**
   * Intelligent high-quality image compression (> 1 MB -> <= 1 MB WebP) powered by
   * PortfolioImageCompressor. Preserves original file safely on error or when <= 1 MB.
   */
  async function compressPosterWithEngine(file, seoTitle) {
    const compressor = window.PortfolioImageCompressor;
    const autoOptEl = document.getElementById('poster-auto-optimize');
    const enabled = autoOptEl ? autoOptEl.checked : true;
    if (!compressor || !enabled) {
      return {
        compressed: false,
        skippedReason: 'disabled',
        fallbackToOriginal: false,
        file,
        originalFile: file,
        originalSize: file.size,
        compressedSize: file.size,
        savedBytes: 0,
        savedPercent: 0,
        originalWidth: null,
        originalHeight: null,
        width: null,
        height: null,
        quality: null,
        format: file.type || '',
        error: '',
      };
    }
    return compressor.compressImageFile(file, {
      thresholdBytes: compressor.ONE_MB,
      targetBytes: compressor.DEFAULT_SAFE_TARGET_BYTES,
      preferredMime: 'image/webp',
      seoFilenameBase: seoTitle || humanizePosterFilename(file.name),
    });
  }

  // --- Poster Upload Queue (Preview Before Upload, Direct Blob Progress & Retry) ---
  function setPosterBanner(message, isError = false) {
    const banner = document.getElementById('poster-upload-banner');
    if (!banner) return;
    if (!message) {
      banner.textContent = '';
      banner.classList.add('hidden');
      banner.classList.remove('is-error');
      return;
    }
    banner.textContent = message;
    banner.classList.toggle('is-error', isError);
    banner.classList.remove('hidden');
  }

  function updateOverallUploadProgress() {
    const wrap = document.getElementById('poster-upload-overall');
    const label = document.getElementById('poster-overall-label');
    const pctEl = document.getElementById('poster-overall-percent');
    const bar = document.getElementById('poster-overall-bar');
    if (!wrap || !bar) return;

    const uploadable = state.posterQueue.filter((item) => item.status !== 'invalid');
    if (!uploadable.length || !state.isUploadingPosters) {
      wrap.classList.add('hidden');
      return;
    }

    const totalPct = Math.round(
      uploadable.reduce((sum, item) => sum + (item.progress || 0), 0) / uploadable.length
    );
    const doneCount = uploadable.filter((item) => item.status === 'done').length;
    wrap.classList.remove('hidden');
    label.textContent = `Uploading posters (${doneCount}/${uploadable.length} completed)...`;
    pctEl.textContent = `${totalPct}%`;
    bar.style.width = `${totalPct}%`;
  }

  function renderPosterQueue() {
    const panel = document.getElementById('poster-upload-queue-panel');
    const grid = document.getElementById('poster-upload-queue-grid');
    const summary = document.getElementById('poster-queue-summary');
    const startBtn = document.getElementById('poster-upload-start-btn');
    const retryAllBtn = document.getElementById('poster-upload-retry-all-btn');
    const clearBtn = document.getElementById('poster-upload-clear-btn');
    if (!panel || !grid) return;

    if (!state.posterQueue.length) {
      panel.classList.add('hidden');
      setPosterBanner('');
      updateOverallUploadProgress();
      return;
    }

    panel.classList.remove('hidden');
    const readyCount = state.posterQueue.filter((i) => i.status === 'ready').length;
    const compressingCount = state.posterQueue.filter((i) => i.status === 'compressing').length;
    const failedCount = state.posterQueue.filter((i) => i.status === 'failed').length;
    const doneCount = state.posterQueue.filter((i) => i.status === 'done').length;
    const invalidCount = state.posterQueue.filter((i) => i.status === 'invalid').length;
    const totalOrigSize = state.posterQueue.reduce((sum, i) => sum + (i.originalSize || i.file?.size || 0), 0);
    const totalUploadSize = state.posterQueue.reduce((sum, i) => sum + ((i.uploadFile || i.file)?.size || 0), 0);

    const sizeSummary =
      totalUploadSize < totalOrigSize
        ? `${formatBytes(totalOrigSize)} → ${formatBytes(totalUploadSize)}`
        : formatBytes(totalOrigSize);
    const parts = [`${state.posterQueue.length} file${state.posterQueue.length === 1 ? '' : 's'} (${sizeSummary})`];
    if (compressingCount) parts.push(`${compressingCount} compressing`);
    if (readyCount) parts.push(`${readyCount} ready`);
    if (doneCount) parts.push(`${doneCount} uploaded`);
    if (failedCount) parts.push(`${failedCount} failed`);
    if (invalidCount) parts.push(`${invalidCount} invalid`);
    summary.textContent = parts.join(' • ');

    const modeBadge = document.getElementById('poster-storage-mode-badge');
    if (modeBadge && state.uploadConfig) {
      if (state.uploadConfig.mode === 'vercel_blob') {
        modeBadge.textContent = `Direct Vercel Blob (up to ${state.uploadConfig.max_file_size_mb || 50} MB)`;
      } else if (state.uploadConfig.mode === 'misconfigured') {
        modeBadge.textContent = 'Vercel Blob Token Missing';
      } else {
        modeBadge.textContent = `Local Storage (up to ${state.uploadConfig.max_file_size_mb || 50} MB)`;
      }
    }

    startBtn.disabled = state.isUploadingPosters || compressingCount > 0 || readyCount === 0;
    startBtn.innerHTML = state.isUploadingPosters
      ? '<i class="fa-solid fa-spinner fa-spin"></i> Uploading...'
      : compressingCount > 0
        ? '<i class="fa-solid fa-spinner fa-spin"></i> Compressing...'
        : `<i class="fa-solid fa-cloud-arrow-up"></i> Upload ${readyCount || ''} Poster${readyCount === 1 ? '' : 's'}`;

    retryAllBtn.classList.toggle('hidden', failedCount === 0);
    retryAllBtn.disabled = state.isUploadingPosters || compressingCount > 0;
    clearBtn.disabled = state.isUploadingPosters || compressingCount > 0;

    const statusMeta = {
      compressing: { label: 'Compressing...', cls: 'status-uploading' },
      ready: { label: 'Ready', cls: '' },
      uploading: { label: 'Uploading', cls: 'status-uploading' },
      saving: { label: 'Saving...', cls: 'status-uploading' },
      done: { label: 'Uploaded ✓', cls: 'status-done' },
      failed: { label: 'Failed', cls: 'status-failed' },
      invalid: { label: 'Invalid', cls: 'status-failed' },
    };

    grid.innerHTML = state.posterQueue
      .map((item) => {
        const st = statusMeta[item.status] || statusMeta.ready;
        const badgeText = item.status === 'uploading' ? `Uploading ${item.progress}%` : st.label;
        const dimsText = item.width && item.height ? `${item.width}×${item.height}px` : 'Detecting...';
        const cardCls =
          item.status === 'failed' || item.status === 'invalid'
            ? 'is-failed'
            : item.status === 'done'
              ? 'is-done'
              : '';
        const disabledSeo =
          item.status === 'compressing' ||
          item.status === 'uploading' ||
          item.status === 'saving' ||
          item.status === 'done' ||
          item.status === 'invalid';
        const autoTitlePlaceholder = humanizePosterFilename(item.file.name);

        const activePreviewSrc =
          item.compressedPreviewUrl && item.previewMode !== 'original'
            ? item.compressedPreviewUrl
            : item.originalPreviewUrl || item.previewUrl;

        const comp = item.compression;
        let compStatsHtml = '';
        if (item.status === 'compressing') {
          compStatsHtml = `<div class="compression-stats-box"><i class="fa-solid fa-spinner fa-spin"></i> Optimizing to &le; 1 MB WebP...</div>`;
        } else if (comp && comp.compressed) {
          const qPct = comp.quality ? ` • Q${Math.round(comp.quality * 100)}` : '';
          compStatsHtml = `
            <div class="compression-stats-box">
              <div class="compression-stats-row">
                <span>${formatBytes(comp.originalSize)} &rarr; <strong>${formatBytes(comp.compressedSize)}</strong></span>
                <span class="compression-pill">-${comp.savedPercent}%</span>
              </div>
              <div>WebP${qPct} &bull; ${comp.width}&times;${comp.height}px</div>
            </div>`;
        } else if (comp && comp.fallbackToOriginal) {
          compStatsHtml = `
            <div class="compression-stats-box is-warn">
              Compression skipped (${escapeHtml(comp.error || 'fallback')}) — original image preserved (${formatBytes(item.originalSize)}).
            </div>`;
        } else if (comp && comp.skippedReason === 'already_under_limit') {
          compStatsHtml = `
            <div class="compression-stats-box is-skipped">
              Original kept (${formatBytes(item.originalSize)} &le; 1 MB — no compression needed)
            </div>`;
        }

        const compareToggleHtml =
          item.compressedPreviewUrl && item.originalPreviewUrl
            ? `<div class="upload-preview-toggle" role="group" aria-label="Preview comparison">
                 <button type="button" class="preview-toggle-btn js-preview-mode ${item.previewMode !== 'original' ? 'active' : ''}" data-uid="${escapeHtml(item.uid)}" data-mode="compressed">Compressed</button>
                 <button type="button" class="preview-toggle-btn js-preview-mode ${item.previewMode === 'original' ? 'active' : ''}" data-uid="${escapeHtml(item.uid)}" data-mode="original">Original</button>
               </div>`
            : '';

        return `
      <div class="upload-queue-card ${cardCls}" data-queue-uid="${escapeHtml(item.uid)}">
        <div class="upload-preview-stage">
          ${
            activePreviewSrc
              ? `<img src="${escapeHtml(activePreviewSrc)}" alt="${escapeHtml(item.seoAlt || autoTitlePlaceholder)}">`
              : `<div class="thumb-placeholder"><i class="fa-solid fa-file-image"></i><span>No preview</span></div>`
          }
          <span class="upload-queue-badge ${st.cls}">${escapeHtml(badgeText)}</span>
          ${compareToggleHtml}
        </div>
        <div class="upload-queue-body">
          <div class="upload-queue-name" title="${escapeHtml(item.file.name)}">${escapeHtml(item.file.name)}</div>
          <div class="upload-queue-meta">${formatBytes((item.uploadFile || item.file).size)} &bull; ${escapeHtml(dimsText)}</div>
          ${compStatsHtml}
          <div class="upload-progress-track">
            <div class="upload-progress-bar ${item.status === 'failed' || item.status === 'invalid' ? 'is-error' : ''}" style="width: ${item.progress}%;"></div>
          </div>
          ${item.error ? `<div class="upload-queue-err">${escapeHtml(item.error)}</div>` : ''}
          <div class="queue-seo-fields">
            <input type="text" class="queue-seo-input js-q-seo" data-uid="${escapeHtml(item.uid)}" data-field="seoTitle" value="${escapeHtml(item.seoTitle || '')}" placeholder="Poster Title (auto: ${escapeHtml(autoTitlePlaceholder)})" ${disabledSeo ? 'disabled' : ''}>
            <input type="text" class="queue-seo-input js-q-seo" data-uid="${escapeHtml(item.uid)}" data-field="seoCategory" list="poster-category-options" value="${escapeHtml(item.seoCategory || '')}" placeholder="Category (default: Poster Design)" ${disabledSeo ? 'disabled' : ''}>
            <input type="text" class="queue-seo-input js-q-seo" data-uid="${escapeHtml(item.uid)}" data-field="seoAlt" value="${escapeHtml(item.seoAlt || '')}" placeholder="Image Alt Text (auto-generated if blank)" ${disabledSeo ? 'disabled' : ''}>
            <input type="text" class="queue-seo-input js-q-seo" data-uid="${escapeHtml(item.uid)}" data-field="seoDescription" value="${escapeHtml(item.seoDescription || '')}" placeholder="SEO Description (auto-generated if blank)" ${disabledSeo ? 'disabled' : ''}>
            <label class="switch-label" style="font-size:0.74rem; color:var(--navbar); margin-top:0.15rem;">
              <input type="checkbox" class="js-q-vis" data-uid="${escapeHtml(item.uid)}" ${item.isPublished !== false ? 'checked' : ''} ${disabledSeo ? 'disabled' : ''}>
              <span>Publish visible on portfolio</span>
            </label>
          </div>
          <div class="upload-queue-footer">
            <div>
              ${
                item.status === 'failed'
                  ? `<button type="button" class="btn btn-outline btn-xs js-queue-retry" data-uid="${escapeHtml(item.uid)}" ${state.isUploadingPosters ? 'disabled' : ''}>
                       <i class="fa-solid fa-rotate-right"></i> Retry
                     </button>`
                  : ''
              }
            </div>
            <button type="button" class="btn btn-outline btn-xs js-queue-remove" data-uid="${escapeHtml(item.uid)}" ${item.status === 'compressing' || item.status === 'uploading' || item.status === 'saving' ? 'disabled' : ''}>
              <i class="fa-solid fa-xmark"></i> Remove
            </button>
          </div>
        </div>
      </div>`;
      })
      .join('');

    grid.querySelectorAll('.js-preview-mode').forEach((btn) =>
      btn.addEventListener('click', () => {
        const entry = state.posterQueue.find((i) => i.uid === btn.dataset.uid);
        if (entry) {
          entry.previewMode = btn.dataset.mode;
          renderPosterQueue();
        }
      })
    );
    grid.querySelectorAll('.js-q-seo').forEach((inp) =>
      inp.addEventListener('input', () => {
        const entry = state.posterQueue.find((i) => i.uid === inp.dataset.uid);
        if (entry) entry[inp.dataset.field] = inp.value;
      })
    );
    grid.querySelectorAll('.js-q-vis').forEach((chk) =>
      chk.addEventListener('change', () => {
        const entry = state.posterQueue.find((i) => i.uid === chk.dataset.uid);
        if (entry) entry.isPublished = chk.checked;
      })
    );
    grid.querySelectorAll('.js-queue-remove').forEach((btn) =>
      btn.addEventListener('click', () => removePosterQueueItem(btn.dataset.uid))
    );
    grid.querySelectorAll('.js-queue-retry').forEach((btn) =>
      btn.addEventListener('click', () => retrySinglePosterItem(btn.dataset.uid))
    );

    updateOverallUploadProgress();
  }

  function revokeQueueItemUrls(item) {
    if (!item) return;
    if (item.originalPreviewUrl) URL.revokeObjectURL(item.originalPreviewUrl);
    if (item.compressedPreviewUrl) URL.revokeObjectURL(item.compressedPreviewUrl);
    if (item.previewUrl && item.previewUrl !== item.originalPreviewUrl && item.previewUrl !== item.compressedPreviewUrl) {
      URL.revokeObjectURL(item.previewUrl);
    }
  }

  function removePosterQueueItem(uid) {
    const idx = state.posterQueue.findIndex((i) => i.uid === uid);
    if (idx < 0) return;
    const [removed] = state.posterQueue.splice(idx, 1);
    revokeQueueItemUrls(removed);
    renderPosterQueue();
  }

  function clearPosterQueue() {
    state.posterQueue.forEach(revokeQueueItemUrls);
    state.posterQueue = [];
    renderPosterQueue();
  }

  async function enqueuePosterFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;

    // Pre-fetch upload policy so file size limits match the server exactly
    if (!state.uploadConfig) {
      try {
        await fetchUploadAuthConfig('graphic_gallery');
      } catch {
        // Proceed with defaults; server will still validate on upload
      }
    }

    const maxBytes = state.uploadConfig?.max_file_size_bytes || DEFAULT_MAX_UPLOAD_BYTES;
    const defaultCat = (document.getElementById('poster-default-category')?.value || '').trim() || 'Poster Design';
    let invalidAdded = 0;
    const toProcess = [];

    for (const file of files) {
      const uid = `pq-${++queueSeq}-${Date.now()}`;
      const validationErr = validateClientImageFile(file, maxBytes);
      const originalPreviewUrl = !validationErr ? URL.createObjectURL(file) : null;
      const needsCompression =
        !validationErr &&
        window.PortfolioImageCompressor &&
        file.size > window.PortfolioImageCompressor.ONE_MB &&
        (document.getElementById('poster-auto-optimize')?.checked ?? true);

      const entry = {
        uid,
        file,
        uploadFile: file,
        originalSize: file.size,
        previewUrl: originalPreviewUrl,
        originalPreviewUrl,
        compressedPreviewUrl: null,
        previewMode: 'compressed',
        compression: null,
        width: null,
        height: null,
        seoTitle: '',
        seoCategory: defaultCat,
        seoAlt: '',
        seoDescription: '',
        isPublished: true,
        status: validationErr ? 'invalid' : needsCompression ? 'compressing' : 'ready',
        progress: 0,
        error: validationErr || '',
      };

      if (validationErr) invalidAdded += 1;
      state.posterQueue.push(entry);
      if (!validationErr) toProcess.push(entry);
    }

    renderPosterQueue();

    // Run automatic compression (> 1 MB -> <= 1 MB WebP) and dimension detection before upload
    for (const entry of toProcess) {
      const result = await compressPosterWithEngine(entry.file, entry.seoTitle || humanizePosterFilename(entry.file.name));
      // Entry may have been removed from queue while compressing
      if (!state.posterQueue.includes(entry)) continue;

      entry.compression = result;
      entry.uploadFile = result.file || entry.file;
      entry.width = result.width || entry.width;
      entry.height = result.height || entry.height;

      if (result.compressed && result.file) {
        entry.compressedPreviewUrl = URL.createObjectURL(result.file);
        entry.previewMode = 'compressed';
      } else if (!entry.width && entry.originalPreviewUrl) {
        const dims = await readImageDimensions(entry.originalPreviewUrl);
        entry.width = dims.width;
        entry.height = dims.height;
      }

      if (entry.status === 'compressing') {
        entry.status = 'ready';
      }
      renderPosterQueue();
    }

    if (invalidAdded > 0) {
      setPosterBanner(
        `${invalidAdded} file(s) could not be queued because of file type or size limits. Check the error messages below.`,
        true
      );
    } else {
      const compressedCount = toProcess.filter((e) => e.compression?.compressed).length;
      const summaryNote =
        compressedCount > 0
          ? `${compressedCount} large poster(s) compressed to ≤ 1 MB WebP. Compare Original vs Compressed previews below, then click "Upload Posters".`
          : `${files.length} poster(s) ready for preview. Click "Upload Posters" to publish them directly.`;
      setPosterBanner(summaryNote, false);
    }

    renderPosterQueue();
  }

  async function uploadSinglePosterQueueItem(item) {
    item.status = 'uploading';
    item.progress = 2;
    item.error = '';
    renderPosterQueue();

    try {
      const seoTitle = (item.seoTitle || '').trim();
      const seoCategory = (item.seoCategory || '').trim() || (document.getElementById('poster-default-category')?.value || '').trim() || 'Poster Design';
      const seoAlt = (item.seoAlt || '').trim();
      const seoDescription = (item.seoDescription || '').trim();

      // Use pre-compressed <= 1 MB WebP file (or compress now if toggled on after queueing)
      let uploadFile = item.uploadFile || item.file;
      if (
        !item.compression &&
        window.PortfolioImageCompressor &&
        uploadFile.size > window.PortfolioImageCompressor.ONE_MB &&
        (document.getElementById('poster-auto-optimize')?.checked ?? true)
      ) {
        const res = await compressPosterWithEngine(uploadFile, seoTitle || humanizePosterFilename(uploadFile.name));
        item.compression = res;
        uploadFile = res.file || uploadFile;
        item.uploadFile = uploadFile;
        if (res.width) item.width = res.width;
        if (res.height) item.height = res.height;
      }

      const directRes = await uploadFileToVercelBlob(uploadFile, {
        folder: 'graphic_gallery',
        width: item.width,
        height: item.height,
        seoFilenameBase: seoTitle || humanizePosterFilename(item.file.name),
        onProgress: (pct) => {
          item.progress = Math.max(2, Math.min(95, pct));
          renderPosterQueue();
        },
      });

      if (directRes.mode === 'vercel_blob' && directRes.blob?.url) {
        item.status = 'saving';
        item.progress = 96;
        renderPosterQueue();

        await apiFetch('/graphic-designs/register-blob/', {
          method: 'POST',
          body: JSON.stringify({
            url: directRes.blob.url,
            pathname: directRes.blob.pathname,
            title: seoTitle || humanizePosterFilename(item.file.name),
            category: seoCategory,
            alt_text: seoAlt,
            seo_description: seoDescription,
            content_type: directRes.blob.contentType || directRes.mime,
            size_bytes: uploadFile.size,
            width: item.width,
            height: item.height,
            is_published: item.isPublished !== false,
          }),
        });
      } else {
        // Local development fallback (single-file XHR with live upload progress & SEO fields)
        const formData = new FormData();
        formData.append('images', uploadFile);
        formData.append('is_published', item.isPublished !== false ? 'true' : 'false');
        if (seoTitle) formData.append('title', seoTitle);
        if (seoCategory) formData.append('category', seoCategory);
        if (seoAlt) formData.append('alt_text', seoAlt);
        if (seoDescription) formData.append('seo_description', seoDescription);
        if (item.width) formData.append('image_width', String(item.width));
        if (item.height) formData.append('image_height', String(item.height));
        await xhrUploadFormData('/graphic-designs/bulk-upload/', formData, (pct) => {
          item.progress = Math.max(2, Math.min(99, pct));
          renderPosterQueue();
        });
      }

      item.status = 'done';
      item.progress = 100;
      item.error = '';
      renderPosterQueue();
      return true;
    } catch (err) {
      item.status = 'failed';
      item.error = err?.message || 'Upload failed. Click Retry to try again.';
      renderPosterQueue();
      return false;
    }
  }

  async function runPosterQueueUploads(targetStatuses = ['ready']) {
    if (state.isUploadingPosters) return;
    const targets = state.posterQueue.filter((item) => targetStatuses.includes(item.status));
    if (!targets.length) return;

    state.isUploadingPosters = true;
    setPosterBanner('');
    renderPosterQueue();

    let succeeded = 0;
    let failed = 0;

    for (const item of targets) {
      const ok = await uploadSinglePosterQueueItem(item);
      if (ok) succeeded += 1;
      else failed += 1;
    }

    state.isUploadingPosters = false;
    renderPosterQueue();

    if (succeeded > 0) {
      await loadGraphicDesigns();
      loadDashboard();
    }

    if (failed === 0 && succeeded > 0) {
      const msg = `Successfully uploaded ${succeeded} poster${succeeded === 1 ? '' : 's'} to the Graphic Design gallery.`;
      setPosterBanner(msg, false);
      showToast(msg);
    } else if (failed > 0 && succeeded > 0) {
      const msg = `Uploaded ${succeeded} poster(s), but ${failed} failed. Click "Retry Failed" to retry.`;
      setPosterBanner(msg, true);
      showToast(msg, true);
    } else if (failed > 0) {
      const msg = `${failed} poster upload${failed === 1 ? '' : 's'} failed. Review the error below and click Retry.`;
      setPosterBanner(msg, true);
      showToast(msg, true);
    }
  }

  async function retrySinglePosterItem(uid) {
    if (state.isUploadingPosters) return;
    const item = state.posterQueue.find((i) => i.uid === uid && i.status === 'failed');
    if (!item) return;

    state.isUploadingPosters = true;
    renderPosterQueue();
    const ok = await uploadSinglePosterQueueItem(item);
    state.isUploadingPosters = false;
    renderPosterQueue();

    if (ok) {
      await loadGraphicDesigns();
      loadDashboard();
      setPosterBanner(`Successfully uploaded "${item.file.name}".`, false);
      showToast(`Uploaded "${item.file.name}".`);
    } else {
      setPosterBanner(`Retry failed for "${item.file.name}": ${item.error}`, true);
      showToast(item.error, true);
    }
  }

  document.getElementById('graphic-status-filter').addEventListener('change', renderGraphicDesigns);
  const bulkInput = document.getElementById('graphic-bulk-upload-input');
  if (bulkInput) {
    bulkInput.addEventListener('change', async (e) => {
      await enqueuePosterFiles(e.target.files);
      e.target.value = '';
    });
  }
  const dropInput = document.getElementById('graphic-dropzone-input');
  if (dropInput) {
    dropInput.addEventListener('change', async (e) => {
      await enqueuePosterFiles(e.target.files);
      e.target.value = '';
    });
  }
  const dropzone = document.getElementById('graphic-dropzone');
  if (dropzone) {
    ['dragenter', 'dragover'].forEach((evtName) => {
      dropzone.addEventListener(evtName, (e) => {
        e.preventDefault();
        dropzone.classList.add('is-dragover');
      });
    });
    ['dragleave', 'drop'].forEach((evtName) => {
      dropzone.addEventListener(evtName, (e) => {
        e.preventDefault();
        dropzone.classList.remove('is-dragover');
      });
    });
    dropzone.addEventListener('drop', async (e) => {
      if (e.dataTransfer?.files?.length) {
        await enqueuePosterFiles(e.dataTransfer.files);
      }
    });
  }
  const startUploadBtn = document.getElementById('poster-upload-start-btn');
  if (startUploadBtn) {
    startUploadBtn.addEventListener('click', () => runPosterQueueUploads(['ready']));
  }
  const retryAllBtn = document.getElementById('poster-upload-retry-all-btn');
  if (retryAllBtn) {
    retryAllBtn.addEventListener('click', () => runPosterQueueUploads(['failed']));
  }
  const clearQueueBtn = document.getElementById('poster-upload-clear-btn');
  if (clearQueueBtn) {
    clearQueueBtn.addEventListener('click', clearPosterQueue);
  }

  async function toggleGraphicPublish(id) {
    const design = state.graphicDesigns.find((x) => x.id === id);
    if (!design) return;
    try {
      await apiFetch(`/graphic-designs/${id}/`, {
        method: 'PATCH',
        body: JSON.stringify({ is_published: !design.is_published }),
      });
      showToast(design.is_published ? 'Poster hidden from gallery.' : 'Poster visible on portfolio.');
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
      showToast('Gallery display order updated.');
      await loadGraphicDesigns();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function deleteGraphicDesign(id) {
    const design = state.graphicDesigns.find((x) => x.id === id);
    if (!design) return;
    if (!window.confirm('Delete this poster from the Graphic Design gallery?')) return;
    try {
      await apiFetch(`/graphic-designs/${id}/`, { method: 'DELETE' });
      showToast('Poster deleted from gallery.');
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
    const folder = document.getElementById('media-upload-folder').value;
    const progressWrap = document.getElementById('media-upload-progress');
    const progressLabel = document.getElementById('media-upload-label');
    const progressPct = document.getElementById('media-upload-percent');
    const progressBar = document.getElementById('media-upload-bar');

    if (progressWrap) progressWrap.classList.remove('hidden');

    let succeeded = 0;
    let compressedCount = 0;
    let totalSavedBytes = 0;
    const errors = [];

    for (let i = 0; i < files.length; i += 1) {
      const rawFile = files[i];
      const setPct = (pct, customText = '') => {
        const overall = Math.round(((i + pct / 100) / files.length) * 100);
        if (progressLabel) {
          progressLabel.textContent = customText || `Uploading ${rawFile.name} (${i + 1}/${files.length})...`;
        }
        if (progressPct) progressPct.textContent = `${overall}%`;
        if (progressBar) progressBar.style.width = `${overall}%`;
      };

      try {
        let uploadFile = rawFile;
        const compressor = window.PortfolioImageCompressor;
        if (compressor && rawFile.size > compressor.ONE_MB) {
          setPct(3, `Compressing ${rawFile.name} (${formatBytes(rawFile.size)}) to ≤ 1 MB WebP...`);
          const compRes = await compressor.compressImageFile(rawFile);
          uploadFile = compRes.file || rawFile;
          if (compRes.compressed) {
            compressedCount += 1;
            totalSavedBytes += compRes.savedBytes || 0;
          }
        }
        setPct(8, `Uploading ${uploadFile.name} (${formatBytes(uploadFile.size)})...`);
        const directRes = await uploadFileToVercelBlob(uploadFile, { folder, onProgress: (pct) => setPct(pct) });
        if (directRes.mode === 'vercel_blob' && directRes.blob?.url) {
          await apiFetch('/admin/media/register-blob/', {
            method: 'POST',
            body: JSON.stringify({ url: directRes.blob.url, folder }),
          });
        } else {
          const formData = new FormData();
          formData.append('folder', folder);
          formData.append('files', uploadFile);
          await xhrUploadFormData('/admin/media/', formData, (pct) => setPct(pct));
        }
        succeeded += 1;
      } catch (err) {
        errors.push(`${rawFile.name}: ${err.message}`);
      }
    }

    e.target.value = '';
    if (progressWrap) progressWrap.classList.add('hidden');
    if (progressBar) progressBar.style.width = '0%';

    if (succeeded > 0) {
      await loadMediaLibrary();
      loadDashboard();
    }
    const savedNote = compressedCount > 0 ? ` (${compressedCount} compressed, saved ${formatBytes(totalSavedBytes)})` : '';
    if (errors.length === 0) {
      showToast(`Uploaded ${succeeded} image(s) successfully${savedNote}.`);
    } else if (succeeded > 0) {
      showToast(`Uploaded ${succeeded} image(s)${savedNote}, ${errors.length} failed: ${errors[0]}`, true);
    } else {
      showToast(errors[0] || 'Media upload failed.', true);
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
      const gscEl = document.getElementById('set-gsc-token');
      if (gscEl) gscEl.value = s.google_site_verification || '';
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
        google_site_verification: (document.getElementById('set-gsc-token')?.value || '').trim(),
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
