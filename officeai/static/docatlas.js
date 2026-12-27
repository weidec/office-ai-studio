(function () {
  'use strict';
  const AI = window.OfficeAI;
  const state = { documents: [], stats: { documents: 0, chunks: 0, characters: 0 }, history: [], sending: false, uploading: false, welcomeHtml: '' };

  function el(id) { return document.getElementById(id); }

  function init() {
    state.welcomeHtml = el('da-messages').innerHTML;
    const drop = el('da-dropzone');
    const fileInput = el('da-file');
    drop.addEventListener('click', function () { fileInput.click(); });
    drop.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); fileInput.click(); }
    });
    ['dragenter', 'dragover'].forEach(function (name) {
      drop.addEventListener(name, function (event) { event.preventDefault(); drop.classList.add('dragover'); });
    });
    ['dragleave', 'dragend'].forEach(function (name) {
      drop.addEventListener(name, function (event) { event.preventDefault(); drop.classList.remove('dragover'); });
    });
    drop.addEventListener('drop', function (event) {
      event.preventDefault(); drop.classList.remove('dragover');
      if (event.dataTransfer && event.dataTransfer.files) handleFiles(event.dataTransfer.files);
    });
    fileInput.addEventListener('change', function () {
      if (fileInput.files && fileInput.files.length) handleFiles(fileInput.files);
      fileInput.value = '';
    });
    el('da-load-sample').addEventListener('click', loadSample);
    el('da-ask').addEventListener('click', function () { sendQuestion(); });
    el('da-clear-chat').addEventListener('click', clearChat);
    el('da-question').addEventListener('input', autoGrow);
    el('da-question').addEventListener('keydown', function (event) {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        sendQuestion();
      }
    });
    el('da-messages').addEventListener('click', function (event) {
      const chip = event.target.closest('.prompt-chip');
      if (chip && chip.dataset.q) {
        el('da-question').value = chip.dataset.q;
        autoGrow();
        sendQuestion();
      }
    });
    el('da-library-list').addEventListener('click', function (event) {
      const button = event.target.closest('.doc-del');
      if (button) deleteDocument(button.dataset.id);
    });
    refreshLibrary().catch(function (error) { AI.toast(error.message, 'error'); });
  }

  function autoGrow() {
    const area = el('da-question');
    area.style.height = 'auto';
    area.style.height = Math.min(area.scrollHeight, 130) + 'px';
  }

  function badgeLabel(fileType) {
    const map = { markdown: 'MD', docx: 'DOCX', pptx: 'PPTX', xlsx: 'XLSX', html: 'HTML', json: 'JSON', jsonl: 'JSONL', csv: 'CSV', text: 'TXT' };
    return map[fileType] || String(fileType || 'DOC').toUpperCase().slice(0, 5);
  }

  function applyLibraryPayload(data) {
    if (data && Array.isArray(data.documents)) state.documents = data.documents;
    if (data && data.stats) state.stats = data.stats;
    renderLibrary();
  }

  async function refreshLibrary() {
    const data = await AI.api('/api/docatlas/library');
    applyLibraryPayload(data);
    return data;
  }

  function renderLibrary() {
    el('da-doc-count').textContent = state.stats.documents + ' 份';
    el('da-chat-sub').textContent = state.stats.documents
      ? state.stats.documents + ' 份资料 · ' + state.stats.chunks + ' 个可检索片段'
      : '先导入资料，再开始对话';
    const list = el('da-library-list');
    if (!state.documents.length) {
      list.innerHTML = '<div class="library-empty">还没有资料。<br>拖入 PDF、Word、PPT、Excel 或 Markdown。</div>';
    } else {
      list.innerHTML = state.documents.map(function (doc) {
        const meta = doc.chunk_count + ' 段' + (doc.pages > 1 ? ' · ' + doc.pages + ' 页' : '') + ' · ' + AI.fileSize(doc.bytes);
        return '<div class="doc-item" title="' + AI.escapeHtml(doc.filename || doc.title) + '">' +
          '<span class="file-badge">' + AI.escapeHtml(badgeLabel(doc.file_type)) + '</span>' +
          '<div class="doc-info"><b>' + AI.escapeHtml(doc.title) + '</b><small>' + AI.escapeHtml(meta) + '</small></div>' +
          '<button class="doc-del" type="button" data-id="' + AI.escapeHtml(doc.id) + '" aria-label="删除资料">×</button></div>';
      }).join('');
    }
    refreshWelcomeSuggestions();
  }

  function refreshWelcomeSuggestions() {
    const container = el('da-suggestions');
    if (!container) return;
    const titles = state.documents.map(function (doc) { return doc.title || ''; }).join(' ');
    let chips;
    if (titles.indexOf('星标观察') >= 0 || titles.indexOf('AI 工具') >= 0) {
      chips = [
        '2026 年 GitHub 星标增长最快的方向是什么？',
        '有哪些 Agent Skills 项目？',
        '引用可核验率的目标是多少？',
        '哪些工作不应该交给 AI 独立完成？'
      ];
    } else if (state.documents.length) {
      const title = state.documents[0].title || '这份资料';
      chips = ['用三句话总结《' + title + '》的核心内容', '有哪些关键结论？', '资料里还有哪些没解决的问题？'];
    } else {
      chips = ['这份资料主要讲了什么？', '有哪些关键结论？', '资料里还有哪些没解决的问题？'];
    }
    container.innerHTML = chips.map(function (q) {
      return '<button class="prompt-chip" type="button" data-q="' + AI.escapeHtml(q) + '">' + AI.escapeHtml(q) + '</button>';
    }).join('');
  }

  async function deleteDocument(id) {
    if (!id || state.sending) return;
    if (!window.confirm('从资料库删除这份文档？已切好的片段也会一起删除。')) return;
    try {
      const data = await AI.api('/api/docatlas/documents/' + encodeURIComponent(id), { method: 'DELETE' });
      applyLibraryPayload(data);
      AI.toast('已删除资料。');
    } catch (error) { AI.toast(error.message, 'error'); }
  }

  async function handleFiles(fileList) {
    if (state.uploading) return;
    const files = Array.from(fileList);
    if (!files.length) return;
    state.uploading = true;
    el('da-dropzone').style.opacity = '.55';
    let okCount = 0;
    for (const file of files) {
      if (file.size > 30 * 1024 * 1024) {
        AI.toast(file.name + ' 超过 30 MB，已跳过。', 'error');
        continue;
      }
      AI.toast('正在解析：' + file.name + ' …');
      try {
        const data = await AI.api('/api/docatlas/ingest?filename=' + encodeURIComponent(file.name), { method: 'POST', body: file });
        applyLibraryPayload(data);
        if (data.duplicate) AI.toast('资料库里已经有同内容的《' + file.name + '》。');
        else { okCount += 1; AI.toast('已入库：' + file.name + '（' + (data.document ? data.document.chunk_count : '') + ' 段）'); }
      } catch (error) {
        AI.toast(file.name + '：' + error.message, 'error', 6500);
      }
    }
    el('da-dropzone').style.opacity = '';
    state.uploading = false;
    if (okCount) el('da-question').focus();
  }

  async function loadSample() {
    if (state.uploading) return;
    state.uploading = true;
    el('da-load-sample').disabled = true;
    try {
      const data = await AI.api('/api/docatlas/sample', { method: 'POST', json: {} });
      applyLibraryPayload(data);
      AI.toast(data.added || data.duplicates ? '示例资料已准备好：新增 ' + data.added + ' 份' + (data.duplicates ? '，已存在 ' + data.duplicates + ' 份' : '') + '。' : '示例资料已存在。');
      if (state.documents.length && !state.sending) el('da-question').focus();
    } catch (error) {
      AI.toast(error.message, 'error');
    } finally {
      state.uploading = false;
      el('da-load-sample').disabled = false;
    }
  }

  function scrollMessages() {
    const box = el('da-messages');
    window.requestAnimationFrame(function () { box.scrollTop = box.scrollHeight; });
  }

  function hideWelcome() {
    const welcome = el('da-welcome');
    if (welcome) welcome.remove();
  }

  function appendUser(text) {
    hideWelcome();
    const node = document.createElement('div');
    node.className = 'message user';
    node.innerHTML = '<div class="avatar">你</div><div class="message-col"><div class="bubble"></div></div>';
    node.querySelector('.bubble').textContent = text;
    el('da-messages').appendChild(node);
    scrollMessages();
  }

  function appendTyping() {
    hideWelcome();
    const node = document.createElement('div');
    node.className = 'message assistant';
    node.dataset.typing = '1';
    node.innerHTML = '<div class="avatar">OA</div><div class="message-col"><div class="bubble">' +
      '<span class="typing-indicator"><i></i><i></i><i></i></span> <span style="color:var(--muted);font-size:11px">正在检索资料并组织回答…</span></div></div>';
    el('da-messages').appendChild(node);
    scrollMessages();
    return node;
  }

  function sourceHtml(citation) {
    return '<details class="source-item" data-n="' + citation.n + '"><summary>' +
      '<span class="source-num">[' + citation.n + ']</span>' +
      '<span class="source-title">' + AI.escapeHtml(citation.title || '来源') + '</span>' +
      (citation.location ? '<span class="source-loc">· ' + AI.escapeHtml(citation.location) + '</span>' : '') +
      '</summary><div class="source-text">' + AI.escapeHtml(citation.snippet || '') + '</div></details>';
  }

  function appendAssistant(data) {
    hideWelcome();
    const node = document.createElement('div');
    node.className = 'message assistant';
    const mode = data.mode === 'llm' ? 'AI 合成' : (data.mode === 'no_context' ? '未找到相关资料' : '原文摘录');
    const modeClass = data.mode === 'llm' ? 'AI 合成' : '';
    let html = '<div class="avatar">OA</div><div class="message-col"><div class="bubble">' + AI.markdownLite(data.answer || '');
    if (data.warning) html += '<div class="bubble-warning">' + AI.escapeHtml(data.warning) + '</div>';
    if (data.citations && data.citations.length) {
      html += '<div class="sources"><div class="sources-title">引用来源 · 点击展开原文</div>' +
        data.citations.map(sourceHtml).join('') + '</div>';
    }
    html += '</div><div class="message-meta"><span class="mode-pill">' + AI.escapeHtml(mode) + '</span>' +
      (data.model ? '<span>模型：' + AI.escapeHtml(data.model) + '</span>' : '') +
      (data.citations && data.citations.length ? '<span>' + data.citations.length + ' 个来源</span>' : '') +
      '</div></div>';
    node.innerHTML = html;
    el('da-messages').appendChild(node);
    // Clicking [1] inside the answer opens the matching evidence.
    node.querySelectorAll('.citation-mark').forEach(function (mark) {
      mark.style.cursor = 'pointer';
      mark.addEventListener('click', function () {
        const number = (mark.textContent.match(/\d+/) || [''])[0];
        const target = node.querySelector('.source-item[data-n="' + number + '"]');
        if (target) { target.open = true; target.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }
      });
    });
    scrollMessages();
    return node;
  }

  function appendFailure(message) {
    hideWelcome();
    const node = document.createElement('div');
    node.className = 'message assistant';
    node.innerHTML = '<div class="avatar">OA</div><div class="message-col"><div class="bubble"><div class="bubble-warning" style="margin-top:0"></div></div></div>';
    node.querySelector('.bubble-warning').textContent = '这次没有拿到回答：' + message;
    el('da-messages').appendChild(node);
    scrollMessages();
  }

  async function sendQuestion() {
    if (state.sending) return;
    const input = el('da-question');
    const question = input.value.trim();
    if (!question) { input.focus(); return; }
    if (!state.documents.length) {
      AI.toast('资料库还是空的。先上传资料，或点左侧「载入示例资料」。', 'error');
      return;
    }
    state.sending = true;
    el('da-ask').disabled = true;
    input.value = '';
    input.style.height = '';
    appendUser(question);
    const typing = appendTyping();
    const history = state.history.slice(-6);
    try {
      const data = await AI.api('/api/docatlas/ask', {
        method: 'POST',
        json: { question: question, history: history, provider: AI.providerForRequest() }
      });
      typing.remove();
      appendAssistant(data);
      state.history.push({ role: 'user', content: question });
      state.history.push({ role: 'assistant', content: String(data.answer || '').slice(0, 4000) });
      if (state.history.length > 12) state.history = state.history.slice(-12);
    } catch (error) {
      typing.remove();
      appendFailure(error.message);
      if (!input.value) { input.value = question; autoGrow(); }
    } finally {
      state.sending = false;
      el('da-ask').disabled = false;
      input.focus();
    }
  }

  async function clearChat() {
    if (state.sending) { AI.toast('正在回答中，等这次完成后再清空。'); return; }
    state.history = [];
    el('da-messages').innerHTML = state.welcomeHtml;
    refreshWelcomeSuggestions();
    AI.toast('对话已清空。资料库不受影响。');
  }

  document.addEventListener('DOMContentLoaded', init);
})();
