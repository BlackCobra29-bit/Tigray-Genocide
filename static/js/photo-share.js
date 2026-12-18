document.addEventListener('click', async (event) => {
  const button = event.target.closest('[data-copy-photo]');
  if (!button) return;

  const url = button.dataset.copyPhoto;
  try {
    await navigator.clipboard.writeText(url);
  } catch {
    window.prompt('Copy this link', url);
    return;
  }

  const label = button.querySelector('span');
  const icon = button.querySelector('i');
  label.textContent = 'Copied!';
  icon.className = 'bi bi-check2';
  setTimeout(() => {
    label.textContent = 'Copy Link';
    icon.className = 'bi bi-link-45deg';
  }, 2000);
});

// GLightbox normally restricts Tab to its own navigation buttons.
document.addEventListener('keydown', (event) => {
  if (event.key !== 'Tab') return;
  const modal = document.getElementById('glightbox-body');
  if (!modal?.querySelector('.current .photo-share')) return;

  const controls = Array.from(modal.querySelectorAll(
    '.current .gslide-desc a, .current .photo-share button, .gbtn:not(.disabled)'
  )).filter(element => element.getClientRects().length);
  event.preventDefault();
  event.stopPropagation();
  const index = controls.indexOf(document.activeElement);
  const next = event.shiftKey ? (index <= 0 ? controls.length - 1 : index - 1) : (index + 1) % controls.length;
  controls[next]?.focus();
});
