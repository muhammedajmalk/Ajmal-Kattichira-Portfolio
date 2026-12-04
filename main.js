/* ==========================================================================
   AJMAL KATTICHIRA - PORTFOLIO INTERACTIVE LOGIC
   ========================================================================== */

document.addEventListener('DOMContentLoaded', () => {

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

  // 3. SCROLL SPY & ACTIVE NAV LINK HIGHLIGHT
  const sections = Array.from(document.querySelectorAll('section'));
  let sectionMetrics = [];
  let scrollTicking = false;

  function updateSectionMetrics() {
    sectionMetrics = sections.map(section => ({
      id: section.getAttribute('id'),
      top: section.offsetTop,
      bottom: section.offsetTop + section.offsetHeight
    }));
  }

  function updateActiveNavLink() {
    let currentSectionId = '';
    const scrollPosition = window.scrollY + 200;

    for (let i = 0; i < sectionMetrics.length; i++) {
      const { id, top, bottom } = sectionMetrics[i];
      if (scrollPosition >= top && scrollPosition < bottom) {
        currentSectionId = id;
        break;
      }
    }

    navLinks.forEach(link => {
      link.classList.remove('active');
      if (link.getAttribute('href') === `#${currentSectionId}`) {
        link.classList.add('active');
      }
    });
    scrollTicking = false;
  }

  updateSectionMetrics();
  window.addEventListener('resize', updateSectionMetrics, { passive: true });
  window.addEventListener('load', updateSectionMetrics, { passive: true });
  window.addEventListener('scroll', () => {
    if (!scrollTicking) {
      scrollTicking = true;
      window.requestAnimationFrame(updateActiveNavLink);
    }
  }, { passive: true });

  // 4. PROJECT CATEGORY FILTERING
  const filterBtns = document.querySelectorAll('.filter-btn');
  const projectCards = document.querySelectorAll('.project-card');

  filterBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      filterBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');

      const filterValue = btn.getAttribute('data-filter');

      projectCards.forEach(card => {
        const category = card.getAttribute('data-category');
        if (filterValue === 'all' || filterValue === category) {
          card.style.display = 'flex';
          setTimeout(() => {
            card.style.opacity = '1';
            card.style.transform = 'translateY(0)';
          }, 50);
        } else {
          card.style.opacity = '0';
          card.style.transform = 'translateY(20px)';
          setTimeout(() => {
            card.style.display = 'none';
          }, 300);
        }
      });
    });
  });

  // 5. EXPANDABLE PROJECT OVERVIEW TOGGLE
  const toggleOverviewBtn = document.getElementById('toggle-overview-btn');
  const closeOverviewBtn = document.getElementById('close-overview-btn');
  const overviewPanel = document.getElementById('project-overview-panel');
  const overlayToggleTriggers = document.querySelectorAll('.toggle-overview-trigger');

  function setOverviewExpanded(isExpanded) {
    if (!overviewPanel || !toggleOverviewBtn) return;
    const btnLabel = toggleOverviewBtn.querySelector('.btn-label');

    if (isExpanded) {
      overviewPanel.removeAttribute('inert');
      overviewPanel.classList.add('expanded');
      overviewPanel.setAttribute('aria-hidden', 'false');
      toggleOverviewBtn.classList.add('active');
      toggleOverviewBtn.setAttribute('aria-expanded', 'true');
      if (btnLabel) btnLabel.textContent = 'Close Details';
    } else {
      overviewPanel.classList.remove('expanded');
      overviewPanel.setAttribute('aria-hidden', 'true');
      overviewPanel.setAttribute('inert', '');
      toggleOverviewBtn.classList.remove('active');
      toggleOverviewBtn.setAttribute('aria-expanded', 'false');
      if (btnLabel) btnLabel.textContent = 'Project Overview';
    }
  }

  if (overviewPanel) {
    overviewPanel.addEventListener('transitionend', () => {
      updateSectionMetrics();
    });
  }

  if (toggleOverviewBtn && overviewPanel) {
    toggleOverviewBtn.addEventListener('click', () => {
      const isExpanded = overviewPanel.classList.contains('expanded');
      setOverviewExpanded(!isExpanded);
    });
  }

  if (closeOverviewBtn && overviewPanel) {
    closeOverviewBtn.addEventListener('click', () => {
      setOverviewExpanded(false);
    });
  }

  overlayToggleTriggers.forEach(trigger => {
    trigger.addEventListener('click', () => {
      if (!overviewPanel) return;
      const isExpanded = overviewPanel.classList.contains('expanded');
      setOverviewExpanded(!isExpanded);
    });
  });

  // 6. CONTACT FORM SUBMISSION & TOAST NOTIFICATION
  const contactForm = document.getElementById('contact-form');
  const toast = document.getElementById('toast');

  if (contactForm) {
    contactForm.addEventListener('submit', (e) => {
      e.preventDefault();

      // Show feedback toast
      if (toast) {
        toast.classList.add('show');
        setTimeout(() => {
          toast.classList.remove('show');
        }, 4000);
      }

      contactForm.reset();
    });
  }

});
