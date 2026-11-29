'use strict';
(() => {
  const key = document.getElementById('ep-key');
  if (key) {
    const toggle = document.getElementById('ep-key-toggle');
    const generate = document.getElementById('ep-key-generate');
    toggle.addEventListener('click', () => {
      const showing = key.type === 'password';
      key.type = showing ? 'text' : 'password';
      toggle.textContent = showing ? 'Hide' : 'Show';
      toggle.setAttribute('aria-pressed', String(showing));
    });
    generate.addEventListener('click', () => {
      if (!window.crypto || !window.crypto.getRandomValues) return;
      key.value = btoa(String.fromCharCode(...window.crypto.getRandomValues(new Uint8Array(32))));
      key.focus();
    });
    window.addEventListener('pagehide', () => {
      document.querySelectorAll('input[type=password], #ep-key, #ep-external-username, #ep-csv').forEach(input => { input.value = ''; });
      key.type = 'password';
    });
  }
  const currentPassword = document.getElementById('ep-current-password');
  const currentToggle = document.getElementById('ep-current-toggle');
  if (currentPassword && currentToggle) {
    function setCurrentVisibility(visible) {
      currentPassword.type = visible ? 'text' : 'password';
      currentToggle.setAttribute('aria-pressed', String(visible));
      const label = visible ? 'Hide Clasvanta password' : 'Show Clasvanta password';
      currentToggle.setAttribute('aria-label', label);
      currentToggle.title = label;
    }
    setCurrentVisibility(false);
    currentToggle.hidden = false;
    currentToggle.addEventListener('click', () => {
      setCurrentVisibility(currentPassword.type === 'password');
    });
    function clearCurrentPassword() {
      currentPassword.value = '';
      setCurrentVisibility(false);
    }
    window.addEventListener('pagehide', clearCurrentPassword);
    window.addEventListener('pageshow', event => {
      if (event.persisted) clearCurrentPassword();
    });
  }
  const area = document.getElementById('ep-secret-area');
  if (!area) return;
  const status = document.getElementById('ep-status');
  const password = document.getElementById('ep-password');
  const username = document.getElementById('ep-username');
  const toggle = area.querySelector('.ep-toggle');
  function clear() {
    username.value = ''; username.removeAttribute('value');
    password.value = ''; password.removeAttribute('value'); password.type = 'password';
    area.querySelectorAll('button').forEach(button => { button.disabled = true; });
    status.textContent = 'Details cleared. Reopen the portal page to reveal them again.';
  }
  area.querySelectorAll('[data-copy]').forEach(button => button.addEventListener('click', async () => {
    const field = document.getElementById(button.dataset.copy);
    if (!field || !field.value) return;
    try {
      await navigator.clipboard.writeText(field.value);
      status.textContent = field === password ? 'Password copied.' : 'Username copied.';
    } catch (_) {
      // Do not silently copy or change the password visibility.
      field.focus(); field.select();
      status.textContent = 'Clipboard access unavailable. Select and copy manually (show password first if needed).';
    }
  }));
  toggle.addEventListener('click', () => {
    const showing = password.type === 'password';
    password.type = showing ? 'text' : 'password';
    toggle.textContent = showing ? 'Hide' : 'Show';
    toggle.setAttribute('aria-pressed', String(showing));
    toggle.setAttribute('aria-label', showing ? 'Hide password' : 'Show password');
  });
  window.addEventListener('pagehide', clear);
  window.addEventListener('pageshow', event => { if (event.persisted) clear(); });
  window.setTimeout(clear, 120000);
})();
