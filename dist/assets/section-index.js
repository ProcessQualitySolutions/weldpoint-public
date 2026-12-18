(() => {
  const nav = document.querySelector('.page-index');
  if (!nav) return;
  const entries = Array.from(nav.querySelectorAll('a[href^="#"]'), link => ({
    link, section: document.getElementById(link.hash.slice(1))
  })).filter(entry => entry.section);
  if (!entries.length) return;
  let pending = false;
  let lastScroll = window.scrollY;
  let pinnedHash = location.hash;

  function refresh() {
    pending = false;
    const threshold = nav.getBoundingClientRect().bottom + 85;
    const scrollY = window.scrollY;
    let current = entries[0];
    if (Math.abs(scrollY - lastScroll) > 2) pinnedHash = '';
    lastScroll = scrollY;
    for (const entry of entries) {
      if (entry.section.getBoundingClientRect().top <= threshold) current = entry;
    }
    if (scrollY > 0 && window.innerHeight + scrollY >= document.documentElement.scrollHeight - 3)
      current = entries[entries.length - 1];
    current = entries.find(entry => entry.link.hash === pinnedHash) || current;

    for (const entry of entries) {
      if (entry === current) entry.link.setAttribute('aria-current', 'location');
      else entry.link.removeAttribute('aria-current');
    }
  }
  function queue() {
    if (!pending) {
      pending = true;
      window.requestAnimationFrame(refresh);
    }
  }
  window.addEventListener('scroll', queue, {passive:true});
  window.addEventListener('resize', queue);
  window.addEventListener('load', () => {lastScroll = window.scrollY; queue()});
  window.addEventListener('hashchange', () => {
    pinnedHash = location.hash;
    lastScroll = window.scrollY;
    queue();
  });
  nav.addEventListener('click', event => {
    const link = event.target.closest('a');
    if (link && link.hash === location.hash) {
      pinnedHash = link.hash;
      lastScroll = window.scrollY;
      queue();
    }
  });
  refresh();
})();
