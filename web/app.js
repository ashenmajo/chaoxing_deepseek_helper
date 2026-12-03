// ============================================================
// Workbench presentation and controls. Backend endpoints and event payloads stay unchanged.
// ============================================================

document.addEventListener('DOMContentLoaded', () => {
  const licenseGate = document.getElementById('licenseGate');
  const licenseForm = document.getElementById('licenseForm');
  const licenseKey = document.getElementById('licenseKey');
  const licenseError = document.getElementById('licenseError');
  const deviceCode = document.getElementById('deviceCode');
  const btnCopyDevice = document.getElementById('btnCopyDevice');
  const btnActivate = document.getElementById('btnActivate');
  const desktopHeader = document.querySelector('.desktop-header');
  const modeSidebar = document.getElementById('modeSidebar');
  const appStage = document.getElementById('appStage');
  const modeButtons = [...document.querySelectorAll('.mode-nav-btn')];
  const appTitle = document.getElementById('appTitle');
  const platformLinkTitle = document.getElementById('platformLinkTitle');
  const platformIconUse = document.getElementById('platformIconUse');
  const engineCaption = document.getElementById('engineCaption');
  const connectionBar = document.getElementById('connectionBar');

  // Elements: Header Status Pills & Actions
  const cdpPill = document.getElementById('cdpPill');
  const cdpDot = document.getElementById('cdpDot');
  const txtCdpShort = document.getElementById('txtCdpShort');
  const dsPill = document.getElementById('dsPill');
  const dsDot = document.getElementById('dsDot');
  const txtDsShort = document.getElementById('txtDsShort');

  const btnLaunch = document.getElementById('btnLaunch');
  const btnRestart = document.getElementById('btnRestart');
  const btnRefresh = document.getElementById('btnRefresh');
  const btnOpenSettings = document.getElementById('btnOpenSettings');

  // Elements: Mission Control Zone
  const heroBadge = document.getElementById('heroBadge');
  const heroChapter = document.getElementById('heroChapter');
  const heroStatus = document.getElementById('heroStatus');
  const meterLabel = document.getElementById('meterLabel');
  const videoSpeedStatus = document.getElementById('videoSpeedStatus');
  const meterVal = document.getElementById('meterVal');
  const meterFill = document.getElementById('meterFill');
  const taskSummary = document.getElementById('taskSummary');
  const taskSummaryLabels = [1, 2, 3].map(index => document.getElementById(`taskSummaryLabel${index}`));
  const taskSummaryValues = [1, 2, 3].map(index => document.getElementById(`taskSummaryValue${index}`));

  const btnStart = document.getElementById('btnStart');
  const btnStop = document.getElementById('btnStop');

  const btnOpenCx = document.getElementById('btnOpenCx');
  const txtCxShort = document.getElementById('txtCxShort');
  const btnOpenDs = document.getElementById('btnOpenDs');
  const txtDsUrlShort = document.getElementById('txtDsUrlShort');

  // Elements: AI Copilot Zone
  const aiEmptyState = document.getElementById('aiEmptyState');
  const aiCardsList = document.getElementById('aiCardsList');
  const aiEmptyTitle = document.getElementById('aiEmptyTitle');
  const aiEmptyText = document.getElementById('aiEmptyText');

  // Elements: Terminal Console Shell
  const consoleLog = document.getElementById('consoleLog');
  const logCountBadge = document.getElementById('logCountBadge');
  const btnClearLog = document.getElementById('btnClearLog');
  const btnToggleExpand = document.getElementById('btnToggleExpand');
  let logCounter = 0;

  // Elements: Settings Slide-over Drawer
  const drawerBackdrop = document.getElementById('drawerBackdrop');
  const settingsDrawer = document.getElementById('settingsDrawer');
  const btnCloseSettings = document.getElementById('btnCloseSettings');
  const settingsForm = document.getElementById('settingsForm');

  const cfgBrowser = document.getElementById('cfgBrowser');
  const cfgPort = document.getElementById('cfgPort');
  const cfgSpeed = document.getElementById('cfgSpeed');
  const cfgSpeedValue = document.getElementById('cfgSpeedValue');
  const cfgDelay = document.getElementById('cfgDelay');
  const cfgMode = document.getElementById('cfgMode');
  const cfgApiKey = document.getElementById('cfgApiKey');
  const apiKeyItem = document.getElementById('apiKeyItem');
  const cfgMute = document.getElementById('cfgMute');
  const cfgNext = document.getElementById('cfgNext');
  const cfgSubmit = document.getElementById('cfgSubmit');

  const toast = document.getElementById('toast');
  const aiEngineTag = document.getElementById('aiEngineTag');
  const aiAnswerCount = document.getElementById('aiMatchRate');
  const btnSaveConfig = document.getElementById('btnSaveConfig');
  const taskProgress = document.getElementById('taskProgress');
  let savedMode = 'web';
  let appMode = 'chaoxing';
  let savedPort = 9222;
  let savedSpeed = 1.0;
  let savedMute = true;
  let savedAutoNext = true;
  let savedAutoSubmit = true;
  let savedDelay = 2.0;
  let taskState = { running: false, paused: false };
  let taskPending = false;
  let statusPending = false;
  let toastTimer;
  let appInitialized = false;
  let authorized = false;
  let statusInterval;

  async function request(url, payload) {
    const options = payload === undefined ? {} : {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    };
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    try {
      const res = await fetch(url, { ...options, signal: controller.signal });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `请求失败（${res.status}）`);
      if (data.success === false) throw new Error(data.message || '操作未成功，请检查浏览器连接');
      return data;
    } finally {
      clearTimeout(timer);
    }
  }

  function showLicensedApp() {
    authorized = true;
    licenseGate.hidden = true;
    modeSidebar.hidden = false;
    appStage.hidden = false;
    drawerBackdrop.hidden = false;
    settingsDrawer.hidden = false;
  }

  function applyModePresentation() {
    const isUlearning = appMode === 'ulearning';
    modeButtons.forEach(button => {
      const active = button.dataset.mode === appMode;
      button.classList.toggle('active', active);
      if (active) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
      button.disabled = taskState.running;
    });
    appTitle.textContent = isUlearning ? '优学院刷题' : '学习通刷课';
    platformLinkTitle.textContent = isUlearning ? '打开优学院' : '打开学习通';
    platformIconUse.setAttribute('href', isUlearning ? '#i-checklist' : '#i-book');
    btnOpenCx.title = isUlearning ? '在调试浏览器中打开优学院' : '在调试浏览器中打开学习通';
    btnOpenDs.hidden = isUlearning;
    connectionBar.classList.toggle('ulearning', isUlearning);
    engineCaption.textContent = isUlearning ? '答案来源' : '答题引擎';
    aiEngineTag.textContent = isUlearning ? '优学院题库' : (savedMode === 'api' ? 'DeepSeekAPI' : 'DeepSeek网页端');
    aiEmptyTitle.textContent = isUlearning ? '暂无刷题结果' : '暂无测验答案';
    aiEmptyText.textContent = isUlearning ? '进入优学院测验后开始任务。' : '检测到测验后显示题目与推荐答案。';
    document.getElementById('taskHeading').textContent = isUlearning ? '当前测验' : '当前任务';
    updateTaskSummary();
    if (!taskState.running) {
      heroChapter.textContent = isUlearning ? '暂无运行测验' : '暂无运行任务';
      heroStatus.textContent = isUlearning
        ? '启动浏览器并进入优学院测验后，点击「开始刷题」。'
        : '启动浏览器并打开课程后，点击「开始刷课」。';
    }
  }

  function updateTaskSummary() {
    const isUlearning = appMode === 'ulearning';
    const speedText = Number.isInteger(savedSpeed) ? savedSpeed.toFixed(1) : String(savedSpeed);
    const items = isUlearning
      ? [
          ['答题间隔', `${savedDelay}s`],
          ['提交方式', savedAutoSubmit ? '自动提交' : '手动确认'],
          ['答案来源', '平台题库']
        ]
      : [
          ['视频倍速', `${speedText}×`],
          ['播放声音', savedMute ? '静音' : '有声'],
          ['章节切换', savedAutoNext ? '自动' : '手动']
        ];
    taskSummary.setAttribute('aria-label', isUlearning ? '当前测验配置' : '当前任务配置');
    items.forEach(([label, value], index) => {
      taskSummaryLabels[index].textContent = label;
      taskSummaryValues[index].textContent = value;
    });
  }

  modeButtons.forEach(button => button.addEventListener('click', async () => {
    const mode = button.dataset.mode;
    if (mode === appMode || taskState.running) return;
    modeButtons.forEach(item => { item.disabled = true; });
    try {
      await request('/api/mode', { mode });
      appMode = mode;
      applyModePresentation();
      await fetchStatus();
     // showToast(mode === 'ulearning' ? '已切换到优学院刷题' : '已切换到学习通刷课');
    } catch (error) {
      showToast(error.message);
    } finally {
      modeButtons.forEach(item => { item.disabled = taskState.running; });
    }
  }));

  function initializeApp() {
    if (appInitialized) return;
    appInitialized = true;
    showLicensedApp();
    loadConfig().then(fetchStatus);
    connectWebSocket();
    statusInterval = setInterval(fetchStatus, 3000);
  }

  async function checkLicense() {
    try {
      const data = await request('/api/license/status');
      deviceCode.textContent = data.device_code || 'DEV-XXXX-XXXX';
      if (data.licensed) {
        initializeApp();
      } else {
        licenseKey.focus();
      }
    } catch (error) {
      licenseError.textContent = '无法读取授权状态：' + error.message;
    }
  }

  btnCopyDevice.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(deviceCode.textContent);
      btnCopyDevice.title = '已复制';
      setTimeout(() => { btnCopyDevice.title = '复制设备码'; }, 1500);
    } catch (_error) {
      licenseError.textContent = '复制失败，请手动选择设备码';
    }
  });

  licenseKey.addEventListener('input', () => {
    licenseKey.value = licenseKey.value.toUpperCase().replace(/[^A-Z0-9-]/g, '');
    licenseError.textContent = '';
  });

  licenseForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!licenseForm.reportValidity() || btnActivate.disabled) return;
    btnActivate.disabled = true;
    btnActivate.querySelector('span').textContent = '正在验证…';
    licenseError.textContent = '';
    try {
      await request('/api/license/activate', { license_key: licenseKey.value.trim() });
      initializeApp();
      showToast('授权成功');
    } catch (error) {
      licenseError.textContent = error.message;
      licenseKey.select();
    } finally {
      btnActivate.disabled = false;
      btnActivate.querySelector('span').textContent = '激活软件';
    }
  });

  // Show Toast
  function showToast(msg, duration = 3000) {
    if (!toast) return;
    clearTimeout(toastTimer);
    toast.innerText = msg;
    toast.classList.add('show');
    toastTimer = setTimeout(() => {
      toast.classList.remove('show');
    }, duration);
  }

  // Drawer Controls
  let previousFocus;
  function openDrawer() {
    previousFocus = document.activeElement;
    settingsDrawer.inert = false;
    settingsDrawer.classList.add('open');
    drawerBackdrop.classList.add('open');
    btnOpenSettings.setAttribute('aria-expanded', 'true');
    document.getElementById('workbench').inert = true;
    document.querySelector('.desktop-header').inert = true;
    document.body.style.overflow = 'hidden';
    btnCloseSettings.focus();
  }

  function closeDrawer() {
    settingsDrawer.classList.remove('open');
    drawerBackdrop.classList.remove('open');
    settingsDrawer.inert = true;
    btnOpenSettings.setAttribute('aria-expanded', 'false');
    document.getElementById('workbench').inert = false;
    document.querySelector('.desktop-header').inert = false;
    document.body.style.overflow = '';
    if (previousFocus) previousFocus.focus();
  }

  btnOpenSettings.addEventListener('click', openDrawer);
  btnCloseSettings.addEventListener('click', closeDrawer);
  drawerBackdrop.addEventListener('click', closeDrawer);
  document.addEventListener('keydown', (event) => {
    if (!settingsDrawer.classList.contains('open')) return;
    if (event.key === 'Escape') closeDrawer();
    if (event.key !== 'Tab') return;
    const controls = [...settingsDrawer.querySelectorAll('button, input, select')]
      .filter(el => !el.disabled && el.getClientRects().length > 0);
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault(); last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault(); first.focus();
    }
  });

  function updateEngineLabel() {
    aiEngineTag.textContent = appMode === 'ulearning'
      ? '优学院题库'
      : (savedMode === 'api' ? 'DeepSeekAPI' : 'DeepSeek网页端');
  }

  // Toggle API Key Field
  cfgMode.addEventListener('change', () => {
    apiKeyItem.style.display = (cfgMode.value === 'api') ? 'flex' : 'none';
  });

  function updateSpeedValue() {
    const speed = Number(cfgSpeed.value);
    const text = Number.isInteger(speed) ? speed.toFixed(1) : String(speed);
    cfgSpeedValue.value = `${text}×`;
    cfgSpeed.setAttribute('aria-valuetext', `${text}倍`);
  }

  cfgSpeed.addEventListener('input', updateSpeedValue);

  // Load Settings
  async function loadConfig() {
    try {
      const data = await request('/api/config');
      appMode = data.app_mode || 'chaoxing';
      savedMode = data.deepseek_mode || 'web';
      savedPort = data.cdp_port || 9222;
      const speed = Number(data.video_speed);
      savedSpeed = Number.isFinite(speed) ? Math.min(16, Math.max(1, Math.round(speed * 4) / 4)) : 1.0;
      savedMute = !!data.video_mute;
      savedAutoNext = !!data.auto_next_chapter;
      savedAutoSubmit = !!data.auto_submit_test;
      savedDelay = Number(data.answer_delay) || 2.0;
      updateEngineLabel();
      cfgBrowser.value = data.browser_type || 'edge';
      cfgPort.value = data.cdp_port || 9222;
      cfgSpeed.value = String(savedSpeed);
      updateSpeedValue();
      cfgDelay.value = data.answer_delay || 2.0;
      cfgMode.value = data.deepseek_mode || 'web';
      cfgApiKey.value = data.deepseek_api_key || '';
      cfgMute.checked = !!data.video_mute;
      cfgNext.checked = !!data.auto_next_chapter;
      cfgSubmit.checked = !!data.auto_submit_test;
      apiKeyItem.style.display = (data.deepseek_mode === 'api') ? 'flex' : 'none';
      applyModePresentation();
    } catch (e) {
      console.error('Failed to load config:', e);
      btnSaveConfig.disabled = true;
      showToast('配置读取失败，请刷新页面后重试');
    }
  }

  // Save Settings
  settingsForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (btnSaveConfig.disabled || !settingsForm.reportValidity()) return;
    const payload = {
      app_mode: appMode,
      browser_type: cfgBrowser.value,
      cdp_port: parseInt(cfgPort.value, 10),
      video_speed: parseFloat(cfgSpeed.value),
      video_mute: cfgMute.checked,
      auto_next_chapter: cfgNext.checked,
      auto_submit_test: cfgSubmit.checked,
      answer_delay: parseFloat(cfgDelay.value),
      deepseek_mode: cfgMode.value,
      deepseek_api_key: cfgApiKey.value.trim()
    };
    btnSaveConfig.disabled = true;
    btnSaveConfig.textContent = '正在保存…';
    try {
      const data = await request('/api/config', payload);
      if (data.success) {
        savedMode = payload.deepseek_mode;
        savedPort = payload.cdp_port;
        savedSpeed = payload.video_speed;
        savedMute = payload.video_mute;
        savedAutoNext = payload.auto_next_chapter;
        savedAutoSubmit = payload.auto_submit_test;
        savedDelay = payload.answer_delay;
        updateEngineLabel();
        updateTaskSummary();
        showToast('设置已保存');
        closeDrawer();
        fetchStatus();
      }
    } catch (err) {
      showToast('保存失败：' + err.message);
    } finally {
      btnSaveConfig.disabled = false;
      btnSaveConfig.textContent = '保存设置';
    }
  });

  // Poll Status
  async function fetchStatus() {
    if (statusPending) return;
    statusPending = true;
    try {
      const data = await request('/api/status');
      const cdp = data.cdp;
      const task = data.task;
      appMode = data.mode || task.mode || appMode;
      applyModePresentation();

      // Update browser connection status
      if (cdp.alive) {
        cdpPill.className = 'status-pill online';
        cdpDot.className = 'dot connected';
        txtCdpShort.innerText = `端口 ${savedPort} · ${cdp.tabs.length} 个页面`;

        // Selected platform status
        const platformTabs = appMode === 'ulearning' ? cdp.ulearning_tabs : cdp.chaoxing_tabs;
        if (platformTabs && platformTabs.length > 0) {
          const platform = platformTabs[0];
          txtCxShort.innerText = platform.title || '已连接';
          txtCxShort.style.color = 'var(--accent)';
        } else {
          txtCxShort.innerText = appMode === 'ulearning' ? '尚未打开测验' : '尚未打开课程';
          txtCxShort.style.color = '';
        }

        // DeepSeek Status
        if (appMode === 'ulearning') {
          dsPill.className = 'status-pill online';
          dsDot.className = 'dot connected';
          txtDsShort.innerText = '平台题库';
          txtDsUrlShort.innerText = '无需 DeepSeek';
          txtDsUrlShort.style.color = '';
        } else if (cdp.deepseek_tabs && cdp.deepseek_tabs.length > 0) {
          dsPill.className = 'status-pill online';
          dsDot.className = 'dot connected';
          txtDsShort.innerText = '网页端已就绪';
          txtDsUrlShort.innerText = '在线就绪';
          txtDsUrlShort.style.color = 'var(--accent)';
        } else {
          dsPill.className = 'status-pill offline';
          dsDot.className = 'dot';
          txtDsShort.innerText = '网页端未连接';
          txtDsUrlShort.innerText = '尚未打开页面';
          txtDsUrlShort.style.color = '';
        }
      } else {
        cdpPill.className = 'status-pill offline';
        cdpDot.className = 'dot';
        txtCdpShort.innerText = `端口 ${savedPort} · 未连接`;
        dsPill.className = 'status-pill offline';
        dsDot.className = 'dot';
        txtDsShort.innerText = '网页端未连接';
        txtCxShort.innerText = '尚未连接';
        txtCxShort.style.color = '';
        txtDsUrlShort.innerText = '尚未连接';
        txtDsUrlShort.style.color = '';
      }

      if (appMode === 'ulearning') {
        dsPill.className = 'status-pill online';
        dsDot.className = 'dot connected';
        txtDsShort.textContent = '平台题库';
      } else if (savedMode === 'api') {
        dsPill.className = 'status-pill';
        dsDot.className = 'dot';
        txtDsShort.textContent = 'API 模式';
      }

      // Update Task Running State
      taskState = task;
      if (!task.running) videoSpeedStatus.hidden = true;
      updateTaskControls();
      return true;

    } catch (e) {
      console.warn('Status poll failed:', e);
      cdpPill.className = dsPill.className = 'status-pill offline';
      cdpDot.className = dsDot.className = 'dot';
      txtCdpShort.textContent = '状态读取失败';
      txtDsShort.textContent = '状态读取失败';
      return false;
    } finally {
      statusPending = false;
    }
  }

  function updateTaskControls() {
    const { running, paused, reconnecting } = taskState;
    const activelyRunning = running && !paused;
    const actionNoun = appMode === 'ulearning' ? '刷题' : '刷课';
    btnStart.disabled = taskPending;
    btnStart.querySelector('span').textContent = activelyRunning ? `正在${actionNoun}` : `开始${actionNoun}`;
    btnStart.querySelector('use').setAttribute('href', activelyRunning ? '#i-pause' : '#i-play');
    btnStart.setAttribute('aria-pressed', String(activelyRunning));
    btnStart.title = activelyRunning ? `暂停${actionNoun}` : (running ? `继续${actionNoun}` : `开始${actionNoun}`);
    btnStop.disabled = taskPending || !running;
    heroBadge.textContent = running ? (paused ? '已暂停' : reconnecting ? '正在重连' : '正在运行') : '等待开始';
    heroBadge.className = `mission-badge${running ? (paused ? ' paused' : ' running') : ''}`;
    modeButtons.forEach(button => { button.disabled = taskPending || running; });
  }

  // Quick Action Buttons
  async function browserAction(button, url, payload, message) {
    button.disabled = true;
    try {
      const data = await request(url, payload);
      showToast(data.message || message);
      setTimeout(fetchStatus, 1500);
    } catch (error) {
      showToast(error.message);
    } finally {
      button.disabled = false;
    }
  }
  btnOpenCx.addEventListener('click', () => browserAction(btnOpenCx,
    '/api/browser/open-tab', {
      url: appMode === 'ulearning' ? 'https://umooc.ulearning.cn/pc.html#/login' : 'https://i.chaoxing.com'
    }, appMode === 'ulearning' ? '已打开优学院' : '已打开学习通'));
  btnOpenDs.addEventListener('click', () => browserAction(btnOpenDs,
    '/api/browser/open-tab', { url: 'https://chat.deepseek.com' }, '已打开 DeepSeek'));
  btnLaunch.addEventListener('click', () => browserAction(btnLaunch,
    '/api/browser/launch', { force_restart: false }, '浏览器启动中'));
  btnRestart.addEventListener('click', () => browserAction(btnRestart,
    '/api/browser/launch', { force_restart: true }, '浏览器已重启'));
  btnRefresh.addEventListener('click', async () => {
    btnRefresh.disabled = true;
    const ok = await fetchStatus();
    showToast(ok ? '连接状态已更新' : '状态读取失败，请检查本地服务');
    btnRefresh.disabled = false;
  });

  // Task Control Triggers
  async function taskAction(action) {
    if (taskPending) return;
    taskPending = true;
    updateTaskControls();
    try {
      const data = await request(`/api/task/${action}`, {});
      showToast(data.message);
      await fetchStatus();
    } catch (error) {
      showToast(error.message);
    } finally {
      taskPending = false;
      updateTaskControls();
    }
  }
  btnStart.addEventListener('click', () => taskAction(
    taskState.running ? (taskState.paused ? 'resume' : 'pause') : 'start'
  ));
  btnStop.addEventListener('click', () => taskAction('stop'));

  // Terminal Console Controls
  btnClearLog.addEventListener('click', () => {
    consoleLog.innerHTML = '<div class="log-empty">日志已清空，新的运行动态将在此显示。</div>';
    logCounter = 0;
    logCountBadge.innerText = '0 条日志';
  });

  let isCollapsed = false;
  btnToggleExpand.addEventListener('click', () => {
    isCollapsed = !isCollapsed;
    if (isCollapsed) {
      consoleLog.classList.add('collapsed');
      btnToggleExpand.innerText = '展开面板';
    } else {
      consoleLog.classList.remove('collapsed');
      btnToggleExpand.innerText = '收起面板';
    }
    btnToggleExpand.setAttribute('aria-expanded', String(!isCollapsed));
  });

  // Append Clean Monospace Log Row (GitHub Light Style)
  function appendLog(message, level = 'info') {
    if (!['info', 'success', 'warning', 'error'].includes(level)) level = 'info';
    consoleLog.querySelector('.log-empty')?.remove();
    logCounter++;
    logCountBadge.innerText = `${logCounter} 条日志`;

    const now = new Date();
    const timeStr = now.toTimeString().split(' ')[0];

    const row = document.createElement('div');
    row.className = 'log-entry-row';

    let tagText = 'INFO';
    if (level === 'success') tagText = 'SUCCESS';
    else if (level === 'warning') tagText = 'WARN';
    else if (level === 'error') tagText = 'ERROR';

    row.innerHTML = `
      <span class="entry-time">[${timeStr}]</span>
      <span class="entry-tag ${level}">${tagText}</span>
      <span class="entry-content">${escapeHtml(message)}</span>
    `;

    consoleLog.appendChild(row);
    consoleLog.scrollTop = consoleLog.scrollHeight;
  }

  function escapeHtml(str) {
    if (str === undefined || str === null) return '';
    return String(str).replace(/&/g, '&amp;')
              .replace(/</g, '&lt;')
              .replace(/>/g, '&gt;');
  }

  function renderMeterValue(current, total, pct, unit = '') {
    const currentPart = document.createElement('span');
    currentPart.className = 'meter-current';
    currentPart.textContent = `${current}${unit}`;

    const separator = document.createElement('span');
    separator.className = 'meter-separator';
    separator.textContent = ' / ';

    const totalPart = document.createElement('span');
    totalPart.className = 'meter-total';
    totalPart.textContent = `${total}${unit}`;

    const percentPart = document.createElement('span');
    percentPart.className = 'meter-percent';
    percentPart.textContent = ` (${pct}%)`;

    meterVal.replaceChildren(currentPart, separator, totalPart, percentPart);
  }

  // Render Clean Native AI Answer Cards
  function renderQuizAnswers(answers, questions = []) {
    aiAnswerCount.textContent = `${Object.keys(answers || {}).length} 题`;
    if (!answers || Object.keys(answers).length === 0) {
      aiEmptyState.style.display = 'block';
      aiCardsList.style.display = 'none';
      return;
    }

    aiEmptyState.style.display = 'none';
    aiCardsList.style.display = 'flex';
    aiCardsList.innerHTML = '';

    const keys = Object.keys(answers).sort((a, b) => parseInt(a) - parseInt(b));

    keys.forEach(k => {
      const qIdx = parseInt(k, 10);
      const qInfo = questions.find(q => q.index === qIdx);
      const answer = String(answers[k]);
      const qType = qInfo ? qInfo.type : (answer.length === 1 && 'ABCD'.includes(answer) ? '单选题' : '选择/判断题');
      const qTitle = qInfo ? qInfo.title : `题目第 ${k} 题`;

      const card = document.createElement('div');
      card.className = 'ai-item-card';
      card.innerHTML = `
        <div class="ai-item-top">
          <span class="ai-q-title">第 ${escapeHtml(k)} 题 · ${escapeHtml(qType)}</span>
          <span class="ai-q-status">已获取推荐</span>
        </div>
        <div class="ai-q-stem">${escapeHtml(qTitle)}</div>
        <div>
          <span class="ai-answer-badge">
            <span>推荐答案</span>
            <b>${escapeHtml(answers[k])}</b>
          </span>
        </div>
      `;
      aiCardsList.appendChild(card);
    });
  }

  // WebSocket Live Connection
  let ws;
  let reconnectTimer;
  function connectWebSocket() {
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
    clearTimeout(reconnectTimer);
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(`${protocol}//${location.host}/ws`);

    ws.onopen = () => {
      console.log('WS connected');
      fetchStatus();
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === 'log') {
          appendLog(msg.data.message, msg.data.level);
        } else if (msg.type === 'status') {
          heroStatus.textContent = msg.data.status;
        } else if (msg.type === 'chapter') {
          videoSpeedStatus.hidden = true;
          heroChapter.innerText = msg.data.title || '正在学习中';
        } else if (msg.type === 'video_speed') {
          const { actual, requested, reason } = msg.data;
          videoSpeedStatus.textContent = `实际 ${actual}× · 设置 ${requested}×${reason ? ` · ${reason}` : ''}`;
          videoSpeedStatus.hidden = false;
        } else if (msg.type === 'progress') {
          // Live Video or Task Progress Meter
          const d = msg.data;
          const pct = Math.min(100, Math.max(0, Number(d.pct) || 0));
          taskProgress.setAttribute('aria-valuenow', String(pct));
          taskProgress.setAttribute('aria-label', d.type === 'video' ? '视频播放进度' : '测验完成进度');
          if (d.type === 'video') {
            meterLabel.innerText = '视频播放实时进度';
            renderMeterValue(d.current, d.duration, d.pct, 's');
          } else if (d.type === 'quiz') {
            videoSpeedStatus.hidden = true;
            meterLabel.innerText = '测验完成进度';
            renderMeterValue(d.current, d.total, d.pct);
          }
          meterFill.style.width = `${pct}%`;
        } else if (msg.type === 'quiz_answers') {
          renderQuizAnswers(msg.data.answers, msg.data.questions || []);
        } else if (msg.type === 'finished') {
          showToast(msg.data.message, 4000);
          fetchStatus();
        }
      } catch (e) {
        console.error('Error handling WS message:', e);
      }
    };

    ws.onclose = () => {
      if (!authorized) return;
      clearTimeout(reconnectTimer);
      reconnectTimer = setTimeout(connectWebSocket, 3000);
    };

    ws.onerror = () => {
      ws.close();
    };
  }

  window.addEventListener('online', () => {
    if (!authorized) return;
    fetchStatus();
    connectWebSocket();
  });

  // Init
  checkLicense();
});
