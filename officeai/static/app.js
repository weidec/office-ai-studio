(function () {
  'use strict';

  const STORAGE_KEY = 'officeai.provider.v1';
  const state = { status: null, provider: { base_url: '', model: '', api_key: '' } };

  function $(selector, root) { return (root || document).querySelector(selector); }
  function $all(selector, root) { return Array.from((root || document).querySelectorAll(selector)); }

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function loadProvider() {
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}') || {};
      return {
        base_url: String(raw.base_url || '').trim(),
        model: String(raw.model || '').trim(),
        api_key: String(raw.api_key || '').trim()
      };
    } catch (error) {
      return { base_url: '', model: '', api_key: '' };
    }
  }

  function persistProvider(provider) {
    state.provider = { base_url: provider.base_url || '', model: provider.model || '', api_key: provider.api_key || '' };
    try {
      if (state.provider.base_url || state.provider.model || state.provider.api_key) {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(state.provider));
      } else {
        localStorage.removeItem(STORAGE_KEY);
      }
    } catch (error) { /* private mode etc. */ }
  }

  function hasLocalProvider() { return !!(state.provider.base_url && state.provider.model); }
  function hasProvider() {
    return hasLocalProvider() || !!(state.status && state.status.provider_env && state.status.provider_env.configured);
  }

  function providerForRequest() {
    return { base_url: state.provider.base_url || '', model: state.provider.model || '', api_key: state.provider.api_key || '' };
  }

  async function api(path, options) {
    options = options || {};
    const init = { method: options.method || 'GET', headers: Object.assign({}, options.headers || {}) };
    if (options.json !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(options.json);
    } else if (options.body !== undefined) {
      init.body = options.body;
    }
    let response;
    try {
      response = await fetch(path, init);
    } catch (error) {
      throw new Error('无法连接本机 OfficeAI 服务——请确认终端里的服务还在运行。');
    }
    const contentType = response.headers.get('content-type') || '';
    let data;
    if (contentType.includes('application/json')) {
      data = await response.json().catch(function () { return {}; });
    } else {
      data = await response.text();
    }
    if (!response.ok) {
      const message = data && data.error ? data.error : (typeof data === 'string' && data ? data.slice(0, 240) : '请求失败（HTTP ' + response.status + '）');
      throw new Error(message);
    }
    return data;
  }

  function toast(message, kind, duration) {
    const stack = document.getElementById('toast-stack');
    if (!stack) return;
    const node = document.createElement('div');
    node.className = 'toast' + (kind === 'error' ? ' err' : '');
    node.textContent = message;
    stack.appendChild(node);
    window.setTimeout(function () {
      node.style.opacity = '0';
      node.style.transform = 'translateY(6px)';
      node.style.transition = 'all .22s ease';
      window.setTimeout(function () { node.remove(); }, 240);
    }, duration || (kind === 'error' ? 5600 : 3600));
  }

  function fmtNumber(value) {
    if (typeof value !== 'number' || !isFinite(value)) return value == null ? '—' : String(value);
    const abs = Math.abs(value);
    let digits = 0;
    if (abs < 10 && !Number.isInteger(value)) digits = 3;
    else if (abs < 1000 && !Number.isInteger(value)) digits = 2;
    let text = value.toLocaleString('zh-CN', { maximumFractionDigits: digits });
    if (text.indexOf('.') >= 0) text = text.replace(/\.?0+$/, '');
    return text;
  }

  function fileSize(bytes) {
    if (bytes == null) return '';
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / 1024 / 1024).toFixed(1) + ' MB';
  }

  function inlineMarkdown(escaped) {
    return escaped
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\[(\d+)\]/g, '<span class="citation-mark">[$1]</span>');
  }

  function markdownLite(text) {
    const lines = escapeHtml(text == null ? '' : text).split(/\r?\n/);
    let html = '';
    let list = null;
    function closeList() {
      if (list) { html += '</' + list + '>'; list = null; }
    }
    for (const raw of lines) {
      const line = raw.replace(/\s+$/, '');
      if (!line.trim()) { closeList(); continue; }
      const heading = line.match(/^\s*#{1,4}\s+(.*)$/);
      if (heading) { closeList(); html += '<p><strong>' + inlineMarkdown(heading[1]) + '</strong></p>'; continue; }
      const unordered = line.match(/^\s*[-*•]\s+(.*)$/);
      if (unordered) {
        if (list !== 'ul') { closeList(); html += '<ul>'; list = 'ul'; }
        html += '<li>' + inlineMarkdown(unordered[1]) + '</li>';
        continue;
      }
      const ordered = line.match(/^\s*\d+[.)、]\s+(.*)$/);
      if (ordered) {
        if (list !== 'ol') { closeList(); html += '<ol>'; list = 'ol'; }
        html += '<li>' + inlineMarkdown(ordered[1]) + '</li>';
        continue;
      }
      closeList();
      html += '<p>' + inlineMarkdown(line) + '</p>';
    }
    closeList();
    return html || '<p></p>';
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (error) { /* fall through */ }
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (error) { ok = false; }
    area.remove();
    return ok;
  }

  // ----- navigation -----
  const VIEW_META = {
    slideloom: { crumb: '演示工坊', title: '演示工坊 · SlideLoom' },
    docatlas: { crumb: '文档智库', title: '文档智库 · DocAtlas' },
    dataprism: { crumb: '数据棱镜', title: '数据棱镜 · DataPrism' }
  };

  function setView(name, updateHash) {
    if (!VIEW_META[name]) name = 'slideloom';
    $all('.nav-item').forEach(function (item) { item.classList.toggle('active', item.dataset.view === name); });
    $all('.view').forEach(function (view) { view.classList.toggle('active', view.id === 'view-' + name); });
    const crumb = document.getElementById('crumb-current');
    if (crumb) crumb.textContent = VIEW_META[name].crumb;
    document.title = VIEW_META[name].title + ' · OfficeAI Studio';
    if (updateHash) {
      try { history.replaceState(null, '', '#' + name); } catch (error) { location.hash = name; }
    }
    document.dispatchEvent(new CustomEvent('officeai:viewchange', { detail: { view: name } }));
  }

  // ----- status pill & settings -----
  function displayModel() {
    if (hasLocalProvider()) return state.provider.model;
    if (state.status && state.status.provider_env) return state.status.provider_env.model || '环境变量模型';
    return '';
  }

  function refreshProviderUi() {
    const pill = document.getElementById('model-status');
    const label = pill ? pill.querySelector('span') : null;
    const online = hasProvider();
    if (pill) pill.classList.toggle('online', online);
    if (label) label.textContent = online ? 'AI 已连接 · ' + displayModel() : '离线模式 · 部分能力可用';
    const top = document.getElementById('top-settings');
    if (top) top.textContent = online ? '模型设置' : '连接模型';
    const env = state.status && state.status.provider_env;
    const note = document.getElementById('provider-env-note');
    if (note) {
      note.textContent = env && env.configured
        ? '服务端环境变量里已经配置了默认模型：' + (env.model || '') + '。这里留空就会使用它。'
        : '还没有配置模型。保存后换一个模型只要再次打开这里。';
    }
    document.dispatchEvent(new CustomEvent('officeai:provider-change', { detail: { online: online, model: displayModel() } }));
  }

  async function refreshStatus() {
    try {
      state.status = await api('/api/status');
    } catch (error) {
      state.status = null;
    }
    refreshProviderUi();
    document.dispatchEvent(new CustomEvent('officeai:status', { detail: state.status }));
  }

  function openSettings() {
    const modal = document.getElementById('settings-modal');
    if (!modal) return;
    const env = state.status && state.status.provider_env ? state.status.provider_env : {};
    document.getElementById('set-base').value = state.provider.base_url || env.base_url || '';
    document.getElementById('set-model').value = state.provider.model || env.model || '';
    document.getElementById('set-key').value = state.provider.api_key || '';
    const result = document.getElementById('test-result');
    result.hidden = true; result.className = 'test-result';
    modal.hidden = false;
    window.setTimeout(function () { document.getElementById('set-base').focus(); }, 30);
  }

  function closeSettings() {
    const modal = document.getElementById('settings-modal');
    if (modal) modal.hidden = true;
  }

  function formProvider() {
    return {
      base_url: document.getElementById('set-base').value.trim(),
      model: document.getElementById('set-model').value.trim(),
      api_key: document.getElementById('set-key').value.trim()
    };
  }

  async function testConnection() {
    const button = document.getElementById('settings-test');
    const result = document.getElementById('test-result');
    const provider = formProvider();
    if (!provider.base_url || !provider.model) {
      result.hidden = false; result.className = 'test-result err';
      result.textContent = '请先填写 Base URL 和模型名称。';
      return;
    }
    result.hidden = false; result.className = 'test-result';
    result.textContent = '正在连接 /models …';
    const old = button.textContent;
    button.disabled = true; button.textContent = '测试中…';
    try {
      const data = await api('/api/provider/test', { method: 'POST', json: { provider: provider } });
      result.className = 'test-result ok';
      let text = '连接成功 ✓' + (data.model_count ? ' 发现 ' + data.model_count + ' 个模型。' : '');
      if (data.models && data.models.length) text += '\n可用示例：' + data.models.slice(0, 5).join('、');
      if (data.configured_model_visible === false) text += '\n注意：模型列表里没看到「' + provider.model + '」，如果调用失败请核对模型名称。';
      result.textContent = text;
    } catch (error) {
      result.className = 'test-result err';
      result.textContent = '连接失败：' + error.message;
    } finally {
      button.disabled = false; button.textContent = old;
    }
  }

  function initSettings() {
    state.provider = loadProvider();
    ['open-settings', 'top-settings'].forEach(function (id) {
      const node = document.getElementById(id);
      if (node) node.addEventListener('click', openSettings);
    });
    const close = document.getElementById('settings-close');
    if (close) close.addEventListener('click', closeSettings);
    const modal = document.getElementById('settings-modal');
    if (modal) modal.addEventListener('click', function (event) { if (event.target === modal) closeSettings(); });
    document.addEventListener('keydown', function (event) { if (event.key === 'Escape') closeSettings(); });
    document.getElementById('settings-test').addEventListener('click', testConnection);
    document.getElementById('settings-clear').addEventListener('click', function () {
      persistProvider({ base_url: '', model: '', api_key: '' });
      ['set-base', 'set-model', 'set-key'].forEach(function (id) { document.getElementById(id).value = ''; });
      refreshProviderUi();
      toast('已清除本地模型配置。');
    });
    document.getElementById('settings-save').addEventListener('click', function () {
      const provider = formProvider();
      if ((provider.base_url && !provider.model) || (!provider.base_url && provider.model)) {
        const result = document.getElementById('test-result');
        result.hidden = false; result.className = 'test-result err';
        result.textContent = 'Base URL 和模型名称需要一起填写。';
        return;
      }
      persistProvider(provider);
      refreshProviderUi();
      closeSettings();
      toast(hasProvider() ? '模型配置已保存到本机浏览器。' : '已切换为离线模式。');
    });
  }

  function initNavigation() {
    $all('.nav-item').forEach(function (item) {
      item.addEventListener('click', function () { setView(item.dataset.view, true); });
    });
    const brand = document.getElementById('brand-home');
    if (brand) brand.addEventListener('click', function () { setView('slideloom', true); });
    const initial = (location.hash || '').replace(/^#/, '');
    setView(VIEW_META[initial] ? initial : 'slideloom', false);
    window.addEventListener('hashchange', function () {
      const name = (location.hash || '').replace(/^#/, '');
      if (VIEW_META[name]) setView(name, false);
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    initSettings();
    initNavigation();
    refreshStatus();
  });

  window.OfficeAI = {
    $: $, $all: $all, api: api, toast: toast, escapeHtml: escapeHtml, markdownLite: markdownLite,
    fmtNumber: fmtNumber, fileSize: fileSize, copyText: copyText,
    providerForRequest: providerForRequest, hasProvider: hasProvider, hasLocalProvider: hasLocalProvider,
    displayModel: displayModel, setView: setView,
    get state() { return state; }
  };
})();
