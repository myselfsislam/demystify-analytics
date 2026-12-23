// Shows one tab at a time. The address keeps the tab (#posts), so links, reload and the Back button work. Used by the Dash app and the static page.
(() => {
  const show = () => {
    const wanted = 'tab-' + (location.hash.slice(1) || 'overview');
    const panels = [...document.querySelectorAll('.panel')];
    if (!panels.length) return false; // Dash draws the page after this file loads
    const chosen = panels.find((p) => p.id === wanted) || panels[0];
    panels.forEach((p) => p.classList.toggle('on', p === chosen));
    document.querySelectorAll('.tabs a').forEach((a) => {
      if ('tab-' + a.hash.slice(1) === chosen.id) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    return true;
  };
  addEventListener('hashchange', show);
  const wait = setInterval(() => { if (show()) clearInterval(wait); }, 50);
})();
