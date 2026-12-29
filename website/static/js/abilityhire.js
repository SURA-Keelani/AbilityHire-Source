(() => {
  'use strict';
  const root = document.documentElement;
  const ar = root.lang === 'ar';
  const t = (en, arabic) => ar ? arabic : en;
  const get = id => document.getElementById(id);
  document.addEventListener('submit', event => {
    const message = event.target.dataset.confirmMessage;
    if (message && !window.confirm(message)) event.preventDefault();
  });
  const load = key => { try { return localStorage.getItem(key); } catch { return null; } };
  const save = (key, value) => { try { localStorage.setItem(key, value); } catch {} };
  const sizes = ['normal', '125', '150', '200'];
  const oldSize = load('ah-text');
  const prefs = {
    text: oldSize === 'large' ? '125' : sizes.includes(oldSize) ? oldSize : 'normal',
    contrast: load('ah-contrast') === 'high',
    spacing: load('ah-spacing') === 'on',
    links: load('ah-links') === 'on',
    motion: load('ah-motion') === 'on'
  };
  const controls = ['contrast', 'spacing', 'links', 'motion'];
  const panel = get('accessibility-tools');
  const summary = panel?.querySelector(':scope > summary');
  const status = get('access-status');
  const radios = [...document.querySelectorAll('input[name="ah-text-size"]')];
  function render() {
    root.dataset.text = prefs.text;
    root.dataset.contrast = prefs.contrast ? 'high' : 'normal';
    controls.slice(1).forEach(key => root.dataset[key] = prefs[key] ? 'on' : 'off');
    for (const key of controls) {
      const input = get('access-' + key);
      if (input) input.checked = prefs[key];
    }
    radios.forEach(radio => radio.checked = radio.value === prefs.text);
  }
  function persist() {
    save('ah-text', prefs.text);
    save('ah-contrast', prefs.contrast ? 'high' : 'normal');
    controls.slice(1).forEach(key => save('ah-' + key, prefs[key] ? 'on' : 'off'));
  }
  function apply(message) {
    render();
    persist();
    if (status) status.textContent = message;
  }
  render();
  radios.forEach(radio => radio.addEventListener('change', () => {
    if (!radio.checked || !sizes.includes(radio.value)) return;
    prefs.text = radio.value;
    apply(t('Text size updated.', 'تم تحديث حجم النص.'));
  }));
  for (const key of controls) {
    get('access-' + key)?.addEventListener('change', event => {
      prefs[key] = event.target.checked;
      apply(t('Display preference updated.', 'تم تحديث تفضيلات العرض.'));
    });
  }
  get('access-reset')?.addEventListener('click', () => {
    prefs.text = 'normal';
    controls.forEach(key => prefs[key] = false);
    apply(t('Default display preferences restored.', 'تمت استعادة تفضيلات العرض الافتراضية.'));
  });
  const focusMain = () => {
    const main = get('main');
    if (main) { main.focus(); main.scrollIntoView({ block: 'start' }); }
  };
  function closePanel(restoreFocus = true) {
    if (panel) panel.open = false;
    if (restoreFocus) summary?.focus();
  }
  get('access-close')?.addEventListener('click', () => closePanel());
  get('access-main')?.addEventListener('click', () => { closePanel(false); focusMain(); });
  document.querySelector('.skip-link')?.addEventListener('click', event => {
    event.preventDefault();
    closePanel(false);
    focusMain();
  });
  panel?.addEventListener('keydown', event => {
    if (event.key === 'Escape' && panel.open) {
      event.preventDefault();
      closePanel();
    }
  });
  panel?.addEventListener('focusout', event => {
    if (panel.open && event.relatedTarget && !panel.contains(event.relatedTarget)) closePanel(false);
  });

  const voice = get('voice-nav');
  const voiceStatus = get('voice-status');
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let active = null;
  const commands = {
    home: ['home', 'الرئيسية'],
    jobs: ['jobs', 'job', 'الوظائف', 'وظائف'],
    matching: ['matching', 'job matching', 'المطابقة', 'مطابقة'],
    dashboard: ['dashboard', 'لوحة التحكم'],
    signin: ['sign in', 'login', 'تسجيل الدخول']
  };
  const normalize = value => value.toLowerCase().trim().replace(/[.!؟،。]+$/u, '').trim();
  const finish = () => {
    active = null;
    if (voice) voice.textContent = t('Start voice navigation', 'ابدأ التنقل الصوتي');
  };
  if (voice && SpeechRecognition) {
    voice.hidden = false;
    voice.addEventListener('click', () => {
      if (active) { try { active.abort(); } catch { finish(); } return; }
      try {
        const recognition = new SpeechRecognition();
        active = recognition;
        recognition.lang = ar ? 'ar-JO' : 'en-US';
        recognition.interimResults = false;
        recognition.continuous = false;
        voice.textContent = t('Stop listening', 'إيقاف الاستماع');
        voiceStatus.textContent = t('Listening for a navigation command…', 'بانتظار أمر التنقل…');
        recognition.onresult = event => {
          if (active !== recognition) return;
          const said = normalize(event.results[0][0].transcript);
          const key = Object.keys(commands).find(k => commands[k].includes(said));
          if (key && voice.dataset[key]) window.location.assign(voice.dataset[key]);
          else voiceStatus.textContent = t('Command unavailable or not recognized.', 'الأمر غير متاح أو لم يتم التعرف عليه.');
        };
        recognition.onerror = event => {
          if (active !== recognition) return;
          voiceStatus.textContent = event.error === 'aborted' ? t('Listening stopped.', 'تم إيقاف الاستماع.') : t('Voice navigation unavailable. Try the navigation links.', 'التنقل الصوتي غير متاح. استخدم روابط التنقل.');
          finish();
        };
        recognition.onend = () => {
          if (active !== recognition) return;
          if (voiceStatus.textContent === t('Listening for a navigation command…', 'بانتظار أمر التنقل…')) voiceStatus.textContent = t('Listening ended.', 'انتهى الاستماع.');
          finish();
        };
        recognition.start();
      } catch {
        finish();
        voiceStatus.textContent = t('Voice navigation unavailable.', 'التنقل الصوتي غير متاح.');
      }
    });
    const voicePanel = voice.closest('details');
    const stopIfHidden = () => {
      if ((!panel?.open || !voicePanel?.open) && active) {
        try { active.abort(); } catch { finish(); }
      }
    };
    panel?.addEventListener('toggle', stopIfHidden);
    voicePanel?.addEventListener('toggle', stopIfHidden);
  } else if (get('voice-unsupported')) get('voice-unsupported').hidden = false;
  const password = get('password');
  const confirm = get('repeatPassword');
  if (password && confirm) {
    const check = () => confirm.setCustomValidity(confirm.value && confirm.value !== password.value ? t('Passwords do not match', 'كلمتا المرور غير متطابقتين') : '');
    password.addEventListener('input', check);
    confirm.addEventListener('input', check);
  }
})();
