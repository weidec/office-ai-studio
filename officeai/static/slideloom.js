(function () {
  'use strict';
  const AI = window.OfficeAI;
  const state = { themes: [], selectedTheme: 'ink', busy: false, ticker: null, deck: null };

  function el(id) { return document.getElementById(id); }

  function init() {
    el('sl-content').addEventListener('input', updateCount);
    el('sl-load-example').addEventListener('click', loadExample);
    el('sl-clear').addEventListener('click', function () {
      el('sl-content').value = '';
      updateCount();
      hideError();
      el('sl-content').focus();
    });
    el('sl-generate').addEventListener('click', generate);
    el('sl-sample').addEventListener('click', loadSample);
    el('sl-back-edit').addEventListener('click', function () {
      el('sl-content').scrollIntoView({ behavior: 'smooth', block: 'center' });
      el('sl-content').focus();
    });
    document.addEventListener('officeai:provider-change', updateHint);
    document.addEventListener('keydown', function (event) {
      const view = el('view-slideloom');
      if (!view || !view.classList.contains('active')) return;
      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
        event.preventDefault();
        generate();
      }
    });
    loadThemes().then(loadStarterTheme).catch(function (error) {
      el('sl-theme-list').innerHTML = '<p class="fineprint">主题加载失败：' + AI.escapeHtml(error.message) + '</p>';
    });
    updateHint();
    updateCount();
  }

  function updateCount() {
    const text = el('sl-content').value || '';
    el('sl-content-count').textContent = text.replace(/\s/g, '').length.toLocaleString('zh-CN') + ' 字';
  }

  function updateHint() {
    const hint = el('sl-mode-hint');
    if (!hint) return;
    if (AI.hasProvider()) {
      hint.textContent = '已连接 ' + AI.displayModel() + '：输入一个主题就能生成完整内容、版式和演讲备注；也可以粘贴你的材料让它重新组织。';
    } else {
      hint.textContent = '未配置模型时，按你给的 Markdown 大纲离线排版；连接模型后，可以直接从主题生成完整内容与演讲备注。';
    }
  }

  async function loadThemes() {
    const data = await AI.api('/api/slideloom/themes');
    state.themes = data.themes || [];
    renderThemes();
  }

  async function loadStarterTheme() {
    try {
      const data = await AI.api('/api/slideloom/examples');
      const wanted = data.theme || 'ink';
      if (state.themes.some(function (theme) { return theme.id === wanted; })) selectTheme(wanted);
    } catch (error) { /* optional */ }
  }

  function renderThemes() {
    const container = el('sl-theme-list');
    container.innerHTML = state.themes.map(function (theme) {
      const bg = /^#[0-9a-fA-F]{3,8}$/.test(theme.bg) ? theme.bg : '#ffffff';
      const ink = /^#[0-9a-fA-F]{3,8}$/.test(theme.ink) ? theme.ink : '#111111';
      const accent = /^#[0-9a-fA-F]{3,8}$/.test(theme.accent) ? theme.accent : '#e5532e';
      return '<button type="button" class="theme-option' + (theme.id === state.selectedTheme ? ' selected' : '') +
        '" role="radio" aria-checked="' + (theme.id === state.selectedTheme) + '" data-theme="' + AI.escapeHtml(theme.id) + '">' +
        '<span class="theme-swatch" style="background:' + bg + ';--swatch-ink:' + ink + ';--swatch-accent:' + accent + '"></span>' +
        '<span style="min-width:0"><b>' + AI.escapeHtml(theme.name) + '</b><small>' + AI.escapeHtml(theme.tagline) + '</small></span></button>';
    }).join('');
    AI.$all('.theme-option', container).forEach(function (button) {
      button.addEventListener('click', function () { selectTheme(button.dataset.theme); });
    });
  }

  function selectTheme(id) {
    state.selectedTheme = id;
    AI.$all('.theme-option').forEach(function (button) {
      const selected = button.dataset.theme === id;
      button.classList.toggle('selected', selected);
      button.setAttribute('aria-checked', selected ? 'true' : 'false');
    });
  }

  async function loadExample() {
    try {
      const data = await AI.api('/api/slideloom/examples');
      el('sl-content').value = data.content || '';
      el('sl-audience').value = data.audience || '';
      if (data.slide_count) {
        const option = Array.from(el('sl-slides').options).find(function (item) { return item.value === String(data.slide_count); });
        if (option) el('sl-slides').value = option.value;
      }
      if (data.theme && state.themes.some(function (theme) { return theme.id === data.theme; })) selectTheme(data.theme);
      updateCount();
      AI.toast('示例大纲已载入。可以直接点「生成演示文稿」看离线排版效果。');
    } catch (error) {
      AI.toast(error.message, 'error');
    }
  }

  function hideError() { el('sl-error').hidden = true; }
  function showError(message) {
    const box = el('sl-error');
    box.textContent = message;
    box.hidden = false;
  }
  function show(view) {
    ['sl-empty', 'sl-loading', 'sl-result'].forEach(function (id) { el(id).hidden = id !== view; });
  }
  function setBusy(busy) {
    state.busy = busy;
    const button = el('sl-generate');
    button.disabled = busy;
    button.querySelector('span').textContent = busy ? '正在生成…' : '生成演示文稿';
    if (busy) {
      hideError();
      show('sl-loading');
      const steps = ['阅读材料 · 提取观点', '设计结构 · 组织节奏', '套用版式 · 生成 PPTX'];
      let step = 0;
      el('sl-loading-step').textContent = steps[0];
      el('sl-loading-title').textContent = '正在把内容排成演示…';
      window.clearInterval(state.ticker);
      state.ticker = window.setInterval(function () {
        step = (step + 1) % steps.length;
        el('sl-loading-step').textContent = steps[step];
      }, 2100);
    } else {
      window.clearInterval(state.ticker);
      state.ticker = null;
    }
  }

  async function generate() {
    if (state.busy) return;
    const content = el('sl-content').value.trim();
    if (!content) {
      showError('先写点内容：粘贴 Markdown 大纲、文章正文，或者只写一个主题。');
      el('sl-content').focus();
      return;
    }
    const payload = {
      content: content,
      theme: state.selectedTheme,
      slide_count: Number(el('sl-slides').value) || 8,
      audience: el('sl-audience').value.trim(),
      author: '',
      provider: AI.providerForRequest()
    };
    setBusy(true);
    try {
      const data = await AI.api('/api/slideloom/generate', { method: 'POST', json: payload });
      showDeck(data, 'generate');
    } catch (error) {
      showError(error.message + (AI.hasProvider() ? '' : '\n提示：没有配置模型时，需要粘贴带 # 标题和 - 要点的 Markdown 大纲；也可以点「载入示例大纲」看效果。'));
      show(state.deck ? 'sl-result' : 'sl-empty');
    } finally {
      setBusy(false);
    }
  }

  async function loadSample() {
    if (state.busy) return;
    setBusy(true);
    el('sl-loading-title').textContent = '正在打开成品示例…';
    try {
      const data = await AI.api('/api/slideloom/sample', { method: 'POST', json: {} });
      showDeck(data, 'sample');
    } catch (error) {
      showError(error.message);
      show(state.deck ? 'sl-result' : 'sl-empty');
    } finally {
      setBusy(false);
    }
  }

  function showDeck(data, origin) {
    state.deck = data;
    hideError();
    const frame = el('sl-frame');
    frame.src = data.preview_url + '?v=' + Date.now();
    el('sl-open-full').href = data.preview_url;
    el('sl-download-html').href = data.html_url;
    el('sl-download-pptx').href = data.pptx_url;
    const modes = { ai: 'AI 生成', outline: '离线排版', sample: '成品示例' };
    el('sl-mode-chip').textContent = modes[data.mode] || '已生成';
    el('sl-deck-title').textContent = data.title || '未命名演示';
    const theme = state.themes.find(function (item) { return item.id === data.theme; });
    el('sl-deck-sub').textContent = data.slide_count + ' 页' + (theme ? ' · ' + theme.name + '主题' : '');
    const warning = el('sl-warning');
    if (data.warnings && data.warnings.length) {
      warning.textContent = '已回退：' + data.warnings.join(' ');
      warning.hidden = false;
    } else {
      warning.hidden = true;
    }
    el('sl-actions').hidden = false;
    show('sl-result');
    if (window.innerWidth < 1180) el('sl-result').scrollIntoView({ behavior: 'smooth', block: 'start' });
    if (origin === 'sample') {
      AI.toast('这是成品示例。你也可以回到左边，用自己的大纲生成一份。');
    } else {
      AI.toast('演示已生成：可以预览、下载 HTML，或下载可编辑 PPTX。');
    }
  }

  document.addEventListener('DOMContentLoaded', init);
})();
