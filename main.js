/* ==========================================================================
   AJMAL KATTICHIRA - PORTFOLIO INTERACTIVE LOGIC
   Includes Dynamic Backend API Integration (Website Development & Graphic Design)
   ========================================================================== */

document.addEventListener('DOMContentLoaded', () => {
  const API_BASE = window.PORTFOLIO_API_BASE || '/api';

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // 1. DYNAMIC TYPING EFFECT IN HERO
  const typingTextEl = document.getElementById('typing-text');
  const roles = [
    'Software Engineer',
    'Graphic & UI/UX Designer',
    'Python & Django Specialist',
    'Full-Stack Developer',
    'Self-Taught Tech Enthusiast'
  ];
  let roleIndex = 0;
  let charIndex = 0;
  let isDeleting = false;
  const typingSpeed = 100;
  const deletingSpeed = 50;
  const delayBetweenRoles = 2000;

  function typeRole() {
    const currentRole = roles[roleIndex];

    if (isDeleting) {
      typingTextEl.textContent = currentRole.substring(0, charIndex - 1);
      charIndex--;
    } else {
      typingTextEl.textContent = currentRole.substring(0, charIndex + 1);
      charIndex++;
    }

    let currentSpeed = isDeleting ? deletingSpeed : typingSpeed;

    if (!isDeleting && charIndex === currentRole.length) {
      currentSpeed = delayBetweenRoles;
      isDeleting = true;
    } else if (isDeleting && charIndex === 0) {
      isDeleting = false;
      roleIndex = (roleIndex + 1) % roles.length;
      currentSpeed = 500;
    }

    setTimeout(typeRole, currentSpeed);
  }

  if (typingTextEl) {
    typeRole();
  }

  // 2. MOBILE NAVIGATION MENU TOGGLE
  const mobileToggle = document.getElementById('mobile-toggle');
  const navMenu = document.getElementById('nav-menu');
  const navLinks = document.querySelectorAll('.nav-link');

  if (mobileToggle && navMenu) {
    mobileToggle.addEventListener('click', () => {
      navMenu.classList.toggle('open');
      const icon = mobileToggle.querySelector('i');
      if (navMenu.classList.contains('open')) {
        icon.className = 'fa-solid fa-xmark';
      } else {
        icon.className = 'fa-solid fa-bars';
      }
    });

    navLinks.forEach(link => {
      link.addEventListener('click', () => {
        navMenu.classList.remove('open');
        const icon = mobileToggle.querySelector('i');
        if (icon) icon.className = 'fa-solid fa-bars';
      });
    });
  }

  // 3. SCROLL SPY & ACTIVE NAV LINK HIGHLIGHT (Zero-Reflow IntersectionObserver)
  const sections = Array.from(document.querySelectorAll('section[id]'));

  function setActiveNavLink(sectionId) {
    if (!sectionId) return;
    navLinks.forEach(link => {
      link.classList.toggle('active', link.getAttribute('href') === `#${sectionId}`);
    });
  }

  navLinks.forEach(link => {
    link.addEventListener('click', () => {
      const targetId = link.getAttribute('href')?.replace('#', '');
      if (targetId) setActiveNavLink(targetId);
    });
  });

  if ('IntersectionObserver' in window && sections.length > 0) {
    const sectionObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach(entry => {
          if (entry.isIntersecting) {
            setActiveNavLink(entry.target.getAttribute('id'));
          }
        });
      },
      {
        rootMargin: '-25% 0px -65% 0px',
        threshold: 0
      }
    );

    sections.forEach(section => sectionObserver.observe(section));
  }

  // 4. PROJECT CATEGORY SWITCHING (Website Development vs Graphic Design)
  const categoryTabs = document.querySelectorAll('.category-tab');
  const websitePanel = document.getElementById('panel-website');
  const graphicPanel = document.getElementById('panel-graphic');

  function switchProjectCategory(targetTab) {
    categoryTabs.forEach(tab => {
      const isSelected = tab.dataset.categoryTab === targetTab;
      tab.classList.toggle('active', isSelected);
      tab.setAttribute('aria-selected', isSelected ? 'true' : 'false');
    });

    if (websitePanel && graphicPanel) {
      const showWebsite = targetTab === 'website';
      websitePanel.classList.toggle('hidden-panel', !showWebsite);
      websitePanel.hidden = !showWebsite;
      graphicPanel.classList.toggle('hidden-panel', showWebsite);
      graphicPanel.hidden = showWebsite;
    }
  }

  categoryTabs.forEach(tab => {
    tab.addEventListener('click', () => {
      switchProjectCategory(tab.dataset.categoryTab);
    });
  });

  // 5. EXPANDABLE PROJECT OVERVIEW TOGGLES (Supports multiple dynamic cards)
  function bindOverviewToggles(rootEl) {
    rootEl.querySelectorAll('.project-card').forEach(card => {
      const toggleBtn = card.querySelector('.js-overview-toggle');
      const closeBtn = card.querySelector('.js-overview-close');
      const overviewPanel = card.querySelector('.project-overview-wrapper');
      const overlayTriggers = card.querySelectorAll('.toggle-overview-trigger');

      if (!toggleBtn || !overviewPanel) return;

      function setExpanded(isExpanded) {
        const btnLabel = toggleBtn.querySelector('.btn-label');
        if (isExpanded) {
          overviewPanel.removeAttribute('inert');
          overviewPanel.classList.add('expanded');
          overviewPanel.setAttribute('aria-hidden', 'false');
          toggleBtn.classList.add('active');
          toggleBtn.setAttribute('aria-expanded', 'true');
          if (btnLabel) btnLabel.textContent = 'Close Details';
        } else {
          overviewPanel.classList.remove('expanded');
          overviewPanel.setAttribute('aria-hidden', 'true');
          overviewPanel.setAttribute('inert', '');
          toggleBtn.classList.remove('active');
          toggleBtn.setAttribute('aria-expanded', 'false');
          if (btnLabel) btnLabel.textContent = 'Project Overview';
        }
      }

      toggleBtn.addEventListener('click', () => {
        setExpanded(!overviewPanel.classList.contains('expanded'));
      });

      if (closeBtn) {
        closeBtn.addEventListener('click', () => setExpanded(false));
      }

      overlayTriggers.forEach(trigger => {
        trigger.addEventListener('click', () => {
          setExpanded(!overviewPanel.classList.contains('expanded'));
        });
      });
    });
  }

  bindOverviewToggles(document);

  // 6. IMAGE-ONLY GRAPHIC DESIGN LIGHTBOX VIEWER
  const lightbox = document.getElementById('design-lightbox');
  const lbMainImg = document.getElementById('lightbox-main-img');
  const lbCloseBtn = document.getElementById('lightbox-close-btn');
  const lbPrevBtn = document.getElementById('lightbox-prev-btn');
  const lbNextBtn = document.getElementById('lightbox-next-btn');

  let lightboxImages = [];
  let lightboxIndex = 0;

  function updateLightboxFrame() {
    if (!lightboxImages.length || !lbMainImg) return;
    const current = lightboxImages[lightboxIndex];
    const src = typeof current === 'string' ? current : current.src;
    const alt = typeof current === 'string' ? 'Graphic design poster preview' : (current.alt || current.title || 'Graphic design poster preview');
    lbMainImg.src = src;
    lbMainImg.alt = alt;
    const hasMultiple = lightboxImages.length > 1;
    if (lbPrevBtn) lbPrevBtn.style.display = hasMultiple ? 'flex' : 'none';
    if (lbNextBtn) lbNextBtn.style.display = hasMultiple ? 'flex' : 'none';
  }

  function openPosterLightbox(images, startIndex = 0) {
    if (!lightbox || !images.length) return;
    lightboxImages = images;
    lightboxIndex = Math.max(0, Math.min(startIndex, images.length - 1));
    updateLightboxFrame();
    lightbox.removeAttribute('inert');
    lightbox.setAttribute('aria-hidden', 'false');
    lightbox.classList.add('active');
    document.body.style.overflow = 'hidden';
  }

  function closeDesignLightbox() {
    if (!lightbox) return;
    lightbox.classList.remove('active');
    lightbox.setAttribute('aria-hidden', 'true');
    lightbox.setAttribute('inert', '');
    document.body.style.overflow = '';
  }

  if (lbCloseBtn) lbCloseBtn.addEventListener('click', closeDesignLightbox);
  if (lbPrevBtn) {
    lbPrevBtn.addEventListener('click', () => {
      if (!lightboxImages.length) return;
      lightboxIndex = (lightboxIndex - 1 + lightboxImages.length) % lightboxImages.length;
      updateLightboxFrame();
    });
  }
  if (lbNextBtn) {
    lbNextBtn.addEventListener('click', () => {
      if (!lightboxImages.length) return;
      lightboxIndex = (lightboxIndex + 1) % lightboxImages.length;
      updateLightboxFrame();
    });
  }
  if (lightbox) {
    lightbox.addEventListener('click', (e) => {
      if (e.target === lightbox) closeDesignLightbox();
    });
  }
  document.addEventListener('keydown', (e) => {
    if (!lightbox || !lightbox.classList.contains('active')) return;
    if (e.key === 'Escape') closeDesignLightbox();
    if (e.key === 'ArrowLeft' && lbPrevBtn) lbPrevBtn.click();
    if (e.key === 'ArrowRight' && lbNextBtn) lbNextBtn.click();
  });

  // 7. DYNAMIC PORTFOLIO DATA LOADER (Website Development, Graphic Design & Site Settings)
  function renderWebsiteProjectsFromAPI(projects) {
    const grid = document.getElementById('website-projects-grid');
    if (!grid) return;

    if (!projects.length) {
      grid.innerHTML = `
        <div class="portfolio-empty-state">
          <p>No published Website Development projects yet.</p>
        </div>`;
      return;
    }

    grid.innerHTML = projects.map((p, idx) => {
      const panelId = `project-overview-panel-${p.id}`;
      const techs = (p.technologies || []).map(t => `<span class="tech-tag">${escapeHtml(t)}</span>`).join('');
      const features = (p.features || []).length
        ? `<div class="project-features-box">
            <h4 class="project-features-heading"><i class="fa-solid fa-list-check"></i> Key Platform Features</h4>
            <ul class="project-features-grid">
              ${p.features.map(f => `<li><i class="fa-solid fa-circle-check"></i> ${escapeHtml(f)}</li>`).join('')}
            </ul>
          </div>`
        : '';

      const thumbHtml = p.thumbnail
        ? `<img src="${escapeHtml(p.thumbnail)}" alt="${escapeHtml(p.title)} live website displayed on Apple iMac monitor" ${idx > 0 ? 'loading="lazy"' : ''} decoding="async" class="project-img">`
        : `<div class="portfolio-empty-state" style="border:none;border-radius:0;"><i class="fa-solid fa-globe" style="font-size:2.5rem;color:var(--forest);"></i></div>`;

      return `
        <div class="project-card featured-project-card" data-category="website" data-project-id="${p.id}">
          <div class="project-img-wrapper device-stage">
            <div class="imac-mockup">
              <div class="imac-body">
                <div class="imac-bezel">
                  <div class="imac-camera" aria-hidden="true"></div>
                  <div class="imac-screen">
                    ${thumbHtml}
                  </div>
                </div>
                <div class="imac-chin" aria-hidden="true">
                  <span class="imac-emblem"></span>
                </div>
              </div>
              <div class="imac-stand-neck" aria-hidden="true"></div>
              <div class="imac-stand-base" aria-hidden="true"></div>
              <div class="imac-floor-shadow" aria-hidden="true"></div>
            </div>
            <div class="project-overlay">
              <button type="button" class="icon-btn toggle-overview-trigger" aria-label="Toggle Project Overview"><i class="fa-solid fa-eye"></i></button>
              ${p.live_url ? `<a href="${escapeHtml(p.live_url)}" target="_blank" rel="noopener noreferrer" class="icon-btn" aria-label="Visit Live Website"><i class="fa-solid fa-arrow-up-right-from-square"></i></a>` : ''}
            </div>
          </div>

          <div class="project-content">
            <div class="project-category">${idx === 0 ? 'Featured Project &bull; ' : ''}Website Development</div>
            <h3 class="project-title">${escapeHtml(p.title)}</h3>

            ${techs ? `<div class="project-tech">${techs}</div>` : ''}

            <div class="project-actions">
              ${p.live_url ? `<a href="${escapeHtml(p.live_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary">Visit Live Website &#8599;</a>` : ''}
              ${p.github_url ? `<a href="${escapeHtml(p.github_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-outline"><i class="fa-brands fa-github"></i> GitHub</a>` : ''}
              <button type="button" class="btn btn-outline js-overview-toggle" aria-expanded="false" aria-controls="${panelId}">
                <span class="btn-label">Project Overview</span> <i class="fa-solid fa-chevron-down overview-chevron"></i>
              </button>
            </div>

            <div class="project-overview-wrapper" id="${panelId}" aria-hidden="true" inert>
              <div class="project-overview-inner">
                <div class="project-overview-content">
                  <div class="overview-section">
                    <h4 class="overview-heading">Description</h4>
                    <p class="project-desc">${escapeHtml(p.description)}</p>
                  </div>
                  ${features}
                  <div class="overview-footer">
                    <button type="button" class="btn btn-outline btn-sm js-overview-close">
                      Show Less <i class="fa-solid fa-chevron-up"></i>
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>`;
    }).join('');

    bindOverviewToggles(grid);
  }

  function renderGraphicDesignsFromAPI(designs) {
    const grid = document.getElementById('graphic-designs-grid');
    if (!grid) return;

    // Collect every published poster image into a pure image-only gallery with SEO alt text & dimensions
    const posterItems = [];
    const seenUrls = new Set();
    (designs || []).forEach(d => {
      const fallbackAlt = d.alt_text || `${d.title || 'Graphic design poster'} — ${d.category || 'Poster Design'} by Ajmal Kattichira (ZYNEX Advertising)`;
      if (d.cover_image && !seenUrls.has(d.cover_image)) {
        seenUrls.add(d.cover_image);
        posterItems.push({
          src: d.cover_image,
          alt: fallbackAlt,
          title: d.title || 'Graphic Design Poster',
          width: d.image_width || null,
          height: d.image_height || null,
        });
      }
      (d.gallery_images || []).forEach(g => {
        if (g.image_path && !seenUrls.has(g.image_path)) {
          seenUrls.add(g.image_path);
          posterItems.push({
            src: g.image_path,
            alt: g.caption || fallbackAlt,
            title: d.title || 'Graphic Design Poster',
            width: null,
            height: null,
          });
        }
      });
    });

    if (!posterItems.length) {
      grid.innerHTML = `
        <div class="portfolio-empty-state">
          <p>No published Graphic Design posters yet.</p>
        </div>`;
      return;
    }

    grid.innerHTML = posterItems.map((item, idx) => {
      const dimAttrs = item.width && item.height ? ` width="${Number(item.width)}" height="${Number(item.height)}"` : '';
      return `
      <button type="button" class="poster-tile" data-poster-idx="${idx}" aria-label="View ${escapeHtml(item.title)}">
        <img src="${escapeHtml(item.src)}" alt="${escapeHtml(item.alt)}"${dimAttrs} loading="lazy" decoding="async" class="poster-tile-img">
      </button>`;
    }).join('');

    grid.querySelectorAll('.poster-tile').forEach(tile => {
      tile.addEventListener('click', () => {
        openPosterLightbox(posterItems, Number(tile.dataset.posterIdx));
      });
    });
  }

  async function hydratePortfolioFromBackend() {
    // Website Development Projects
    try {
      const res = await fetch(`${API_BASE}/website-projects/`);
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data.projects)) {
          renderWebsiteProjectsFromAPI(data.projects);
        }
      }
    } catch {
      // Static HTML fallback remains intact when served without backend
    }

    // Graphic Design Works
    try {
      const res = await fetch(`${API_BASE}/graphic-designs/`);
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data.designs)) {
          renderGraphicDesignsFromAPI(data.designs);
        }
      }
    } catch {
      const grid = document.getElementById('graphic-designs-grid');
      if (grid) {
        grid.innerHTML = '<div class="portfolio-empty-state"><p>Start the local Django backend to load Graphic Design works.</p></div>';
      }
    }

    // Site Settings sync (non-destructive)
    try {
      const res = await fetch(`${API_BASE}/site-settings/`);
      if (res.ok) {
        const s = await res.json();
        const emailText = document.querySelector('#contact .contact-info-item:nth-child(1) p');
        const locText = document.querySelector('#contact .contact-info-item:nth-child(2) p');
        const availText = document.querySelector('#contact .contact-info-item:nth-child(4) p');
        if (emailText && s.contact_email) emailText.textContent = s.contact_email;
        if (locText && s.location) locText.textContent = s.location;
        if (availText && s.availability) availText.textContent = s.availability;
      }
    } catch {
      // Ignore if backend offline
    }
  }

  hydratePortfolioFromBackend();

  // 8. NAVBAR SCROLL GLASSMORPHISM, HERO PARALLAX, SCROLL REVEAL & SKILL BAR ANIMATIONS
  const navbarEl = document.getElementById('navbar');
  if (navbarEl) {
    const syncNavbarScroll = () => {
      navbarEl.classList.toggle('scrolled', window.scrollY > 24);
    };
    syncNavbarScroll();
    window.addEventListener('scroll', syncNavbarScroll, { passive: true });
  }

  const prefersReducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const finePointer = window.matchMedia && window.matchMedia('(pointer: fine)').matches;

  // Subtle Hero Pointer Parallax (Desktop fine pointer only, reduced-motion safe)
  const heroSection = document.getElementById('hero');
  const heroVisual = document.querySelector('.hero-visual');
  if (!prefersReducedMotion && finePointer && heroSection && heroVisual) {
    let rafId = null;
    let targetX = 0;
    let targetY = 0;

    const applyParallax = () => {
      rafId = null;
      heroVisual.style.transform = `translate3d(${targetX}px, ${targetY}px, 0)`;
    };

    heroSection.addEventListener('pointermove', (e) => {
      const rect = heroSection.getBoundingClientRect();
      const nx = (e.clientX - rect.left) / rect.width - 0.5;
      const ny = (e.clientY - rect.top) / rect.height - 0.5;
      targetX = Math.round(nx * -14 * 10) / 10;
      targetY = Math.round(ny * -10 * 10) / 10;
      if (!rafId) rafId = window.requestAnimationFrame(applyParallax);
    }, { passive: true });

    heroSection.addEventListener('pointerleave', () => {
      targetX = 0;
      targetY = 0;
      if (!rafId) rafId = window.requestAnimationFrame(applyParallax);
    }, { passive: true });
  }

  if (!prefersReducedMotion && 'IntersectionObserver' in window) {
    // Staggered Section & Card Reveal
    const revealSelectors = [
      '.section-header',
      '.about-card',
      '.stat-card',
      '.skill-category-card',
      '.service-card',
      '.contact-info-item',
      '.contact-form-card',
    ];
    const revealNodes = document.querySelectorAll(revealSelectors.join(', '));
    revealNodes.forEach((node) => {
      const siblings = node.parentElement ? Array.from(node.parentElement.children) : [];
      const siblingIdx = Math.max(0, siblings.indexOf(node));
      node.style.setProperty('--reveal-delay', `${Math.min(siblingIdx * 80, 320)}ms`);
      node.classList.add('reveal-ready');
    });

    const revealObserver = new IntersectionObserver(
      (entries, obs) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
            obs.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: '0px 0px -36px 0px' }
    );
    revealNodes.forEach((node) => revealObserver.observe(node));

    // Animated Skill Progress Indicators
    const skillCards = document.querySelectorAll('.skill-category-card');
    const skillBars = document.querySelectorAll('.progress-bar-fill');
    skillBars.forEach((bar) => bar.classList.add('bar-pending'));

    const skillObserver = new IntersectionObserver(
      (entries, obs) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            const bars = entry.target.querySelectorAll('.progress-bar-fill');
            bars.forEach((bar, idx) => {
              bar.style.transitionDelay = `${idx * 95}ms`;
              bar.classList.remove('bar-pending');
              bar.classList.add('bar-animated');
            });
            obs.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.2 }
    );
    skillCards.forEach((card) => skillObserver.observe(card));
  }

  // 9. SIMPLIFIED 3-FIELD CONTACT FORM SUBMISSION (Full Name, Subject, Contact Number)
  const contactForm = document.getElementById('contact-form');
  const toast = document.getElementById('toast');
  const toastTitle = document.getElementById('toast-title');
  const toastBody = document.getElementById('toast-body');
  const toastIcon = document.getElementById('toast-icon');
  let toastHideTimer = null;

  function showFormToast(title, body, isError = false) {
    if (!toast) return;
    if (toastTitle) toastTitle.textContent = title;
    if (toastBody) toastBody.textContent = body;
    if (toastIcon) {
      toastIcon.className = isError ? 'fa-solid fa-circle-exclamation' : 'fa-solid fa-circle-check';
      toastIcon.style.color = isError ? '#D96A3B' : 'var(--secondary)';
    }
    toast.classList.add('show');
    clearTimeout(toastHideTimer);
    toastHideTimer = setTimeout(() => toast.classList.remove('show'), 4200);
  }

  if (contactForm) {
    contactForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const nameInput = document.getElementById('contact-name');
      const subjectInput = document.getElementById('contact-subject');
      const phoneInput = document.getElementById('contact-phone');
      const submitBtn = document.getElementById('contact-submit-btn');

      const full_name = (nameInput?.value || '').trim();
      const subject = (subjectInput?.value || '').trim();
      const contact_number = (phoneInput?.value || '').trim();
      const digits = contact_number.replace(/\D/g, '');

      if (full_name.length < 2) {
        showFormToast('Full Name Required', 'Please enter your full name.', true);
        nameInput?.focus();
        return;
      }
      if (subject.length < 2) {
        showFormToast('Subject Required', 'Please enter a subject for your inquiry.', true);
        subjectInput?.focus();
        return;
      }
      if (digits.length < 7 || digits.length > 15) {
        showFormToast('Valid Contact Number Required', 'Please enter a valid phone number (7–15 digits).', true);
        phoneInput?.focus();
        return;
      }

      if (submitBtn) submitBtn.disabled = true;
      try {
        const res = await fetch(`${API_BASE}/contact/`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ full_name, subject, contact_number }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          const msg =
            data.detail ||
            (typeof data === 'object' ? Object.values(data).flat().join(' ') : '') ||
            'Unable to submit inquiry. Please try again.';
          showFormToast('Submission Error', msg, true);
          return;
        }
        showFormToast(
          'Inquiry Submitted Successfully!',
          data.message || 'Thank you for contacting Ajmal Kattichira. I will get back to you soon.'
        );
        contactForm.reset();
      } catch {
        showFormToast('Network Error', 'Could not reach the server. You can also message directly on WhatsApp (+91 9747380130).', true);
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  }

});
