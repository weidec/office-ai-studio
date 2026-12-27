(function () {
  'use strict';
  const AI = window.OfficeAI;
  const state = { datasets: [], current: null, detail: null, result: null, busy: false, uploading: false };

  function el(id) { return document.getElementById(id); }

  function init() {
    const drop = el('dp-dropzone');
    const fileInput = el('dp-file');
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
      if (event.dataTransfer && event.dataTransfer.files) uploadFiles(event.dataTransfer.files);
    });
    fileInput.addEventListener('change', function () {
      if (fileInput.files && fileInput.files.length) uploadFiles(fileInput.files);
      fileInput.value = '';
    });
    el('dp-load-sample').addEventListener('click', loadSample);
    el('dp-ask').addEventListener('click', askInPlainLanguage);
    el('dp-question').addEventListener('keydown', function (event) {
      if (event.key === 'Enter' && !event.isComposing) { event.preventDefault(); askInPlainLanguage(); }
    });
    el('dp-suggestions').addEventListener('click', function (event) {
      const button = event.target.closest('.suggestion');
      if (!button || state.busy) return;
      const index = Number(button.dataset.index);
      const item = state.detail && state.detail.suggestions ? state.detail.suggestions[index] : null;
      if (item) {
        el('dp-question').value = item.question;
        runRequest({ dataset_id: state.current.id, plan: item.plan }, item.question);
      }
    });
    el('dp-dataset-list').addEventListener('click', function (event) {
      const del = event.target.closest('.dataset-del');
      if (del) { event.stopPropagation(); deleteDataset(del.dataset.id); return; }
      const row = event.target.closest('.dataset-item');
      if (row && row.dataset.id !== (state.current && state.current.id)) selectDataset(row.dataset.id);
    });
    el('dp-dataset-list').addEventListener('keydown', function (event) {
      const row = event.target.closest('.dataset-item');
      if (row && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault(); selectDataset(row.dataset.id);
      }
    });
    el('dp-copy').addEventListener('click', copyConclusion);
    document.addEventListener('officeai:provider-change', updateModeAndHint);
    loadDatasets().then(function (datasets) {
      if (datasets.length && !state.current) selectDataset(datasets[datasets.length - 1].id);
    }).catch(function (error) { AI.toast(error.message, 'error'); });
    updateModeAndHint();
  }

  function updateModeAndHint() {
    const tag = el('dp-question-mode');
    const hint = el('dp-ask-hint');
    if (!tag || !hint) return;
    if (AI.hasProvider()) {
      tag.textContent = '自然语言分析 · AI 已连接';
      tag.classList.add('online');
      hint.textContent = '用自然语言提问：模型只输出受限的分析计划（分组 / 聚合 / 筛选），实际数字由本地 pandas 计算，不会执行模型生成的代码。';
    } else {
      tag.textContent = '建议问题 · 离线可算';
      tag.classList.remove('online');
      hint.textContent = '没有配置模型时，可以直接点上面的建议问题——每个问题都带着预先定义好的安全分析计划。';
    }
  }

  async function loadDatasets() {
    const data = await AI.api('/api/dataprism/datasets');
    state.datasets = data.datasets || [];
    renderDatasets();
    return state.datasets;
  }

  function renderDatasets() {
    el('dp-dataset-count').textContent = state.datasets.length + ' 个';
    const list = el('dp-dataset-list');
    if (!state.datasets.length) {
      list.innerHTML = '<div class="library-empty">还没有表格。<br>上传 CSV / XLSX，或载入示例数据。</div>';
      return;
    }
    list.innerHTML = state.datasets.map(function (item) {
      const active = state.current && state.current.id === item.id ? ' active' : '';
      return '<div class="dataset-item' + active + '" role="button" tabindex="0" data-id="' + AI.escapeHtml(item.id) + '">' +
        '<span class="data-symbol">▦</span><div><b>' + AI.escapeHtml(item.title) + '</b><small>' + item.rows.toLocaleString('zh-CN') + ' 行 · ' + item.columns + ' 列 · ' + AI.escapeHtml(String(item.file_type || '').toUpperCase()) + '</small></div>' +
        '<button class="dataset-del" type="button" data-id="' + AI.escapeHtml(item.id) + '" aria-label="删除数据集">×</button></div>';
    }).join('');
  }

  async function uploadFiles(fileList) {
    if (state.uploading) return;
    const files = Array.from(fileList);
    if (!files.length) return;
    state.uploading = true;
    el('dp-dropzone').style.opacity = '.55';
    for (const file of files) {
      if (file.size > 30 * 1024 * 1024) { AI.toast(file.name + ' 超过 30 MB，已跳过。', 'error'); continue; }
      AI.toast('正在读取表格：' + file.name + ' …');
      try {
        const data = await AI.api('/api/dataprism/upload?filename=' + encodeURIComponent(file.name), { method: 'POST', body: file });
        await loadDatasets();
        state.current = data.dataset;
        state.detail = data;
        state.result = null;
        renderDatasets();
        renderWorkspace();
        AI.toast('已载入：' + data.dataset.title + '（' + data.dataset.rows.toLocaleString('zh-CN') + ' 行）');
      } catch (error) {
        AI.toast(file.name + '：' + error.message, 'error', 6500);
      }
    }
    el('dp-dropzone').style.opacity = '';
    state.uploading = false;
  }

  async function loadSample() {
    if (state.uploading) return;
    state.uploading = true;
    el('dp-load-sample').disabled = true;
    try {
      const data = await AI.api('/api/dataprism/sample', { method: 'POST', json: {} });
      await loadDatasets();
      state.current = data.dataset;
      state.detail = data;
      state.result = null;
      renderDatasets();
      renderWorkspace();
      AI.toast('示例数据已载入：精品咖啡店销售。点一个建议问题试试。');
    } catch (error) {
      AI.toast(error.message, 'error');
    } finally {
      state.uploading = false;
      el('dp-load-sample').disabled = false;
    }
  }

  async function selectDataset(id) {
    if (state.busy && state.current && id === state.current.id) return;
    try {
      const data = await AI.api('/api/dataprism/datasets/' + encodeURIComponent(id));
      state.current = data.dataset;
      state.detail = data;
      state.result = null;
      renderDatasets();
      renderWorkspace();
    } catch (error) {
      AI.toast(error.message, 'error');
    }
  }

  async function deleteDataset(id) {
    if (state.busy) { AI.toast('正在分析中，等这次完成后再删除。'); return; }
    if (!window.confirm('删除这个数据集？本地保存的表格副本也会一起删除。')) return;
    try {
      const data = await AI.api('/api/dataprism/datasets/' + encodeURIComponent(id), { method: 'DELETE' });
      const wasCurrent = state.current && state.current.id === id;
      state.datasets = data.datasets || [];
      if (wasCurrent) {
        state.current = null; state.detail = null; state.result = null;
        renderWorkspace();
        if (state.datasets.length) await selectDataset(state.datasets[state.datasets.length - 1].id);
      }
      renderDatasets();
      AI.toast('数据集已删除。');
    } catch (error) { AI.toast(error.message, 'error'); }
  }

  function renderKpis(profile) {
    const missing = (profile.column_details || []).reduce(function (sum, col) { return sum + (col.missing || 0); }, 0);
    const cards = [
      [profile.rows.toLocaleString('zh-CN'), '行数据'],
      [profile.columns, '个字段'],
      [profile.numeric_columns.length, '个数字字段'],
      [missing.toLocaleString('zh-CN'), '个缺失值']
    ];
    el('dp-kpis').innerHTML = cards.map(function (card) {
      return '<div class="kpi-card"><b>' + AI.escapeHtml(String(card[0])) + '</b><span>' + AI.escapeHtml(String(card[1])) + '</span></div>';
    }).join('');
  }

  function typeLabel(type) {
    return { number: '数字', date: '日期', category: '类别', text: '文本', boolean: '布尔' }[type] || type;
  }

  function renderColumns(details) {
    const container = el('dp-columns');
    container.innerHTML = details.map(function (col) {
      let stats = '缺失 ' + col.missing_pct + '% · 唯一 ' + col.unique;
      let extra = '';
      if (col.type === 'number' && col.mean !== undefined) {
        stats = '均值 ' + AI.fmtNumber(col.mean) + ' · 范围 ' + AI.fmtNumber(col.min) + '–' + AI.fmtNumber(col.max);
        if (col.histogram && col.histogram.counts) {
          const max = Math.max.apply(null, col.histogram.counts.concat([1]));
          extra += '<div class="hist" aria-hidden="true">' + col.histogram.counts.map(function (count) {
            const height = Math.max(2, Math.round(count / max * 100));
            return '<i style="height:' + height + '%" title="' + AI.escapeHtml(String(count)) + '"></i>';
          }).join('') + '</div>';
        }
      } else if (col.type === 'date') {
        stats = (col.min || '') + ' → ' + (col.max || '') + ' · 缺失 ' + col.missing_pct + '%';
      } else if (col.top_values && col.top_values.length) {
        extra += '<div class="top-values">' + col.top_values.slice(0, 3).map(function (entry) {
          return AI.escapeHtml(entry.value) + ' (' + entry.count + ')';
        }).join(' · ') + '</div>';
      }
      const safeType = ['number', 'date', 'category', 'text', 'boolean'].indexOf(col.type) >= 0 ? col.type : 'text';
      return '<div class="col-card"><div class="col-head"><b title="' + AI.escapeHtml(col.name) + '">' + AI.escapeHtml(col.name) + '</b>' +
        '<span class="type-tag ' + safeType + '">' + typeLabel(safeType) + '</span></div>' +
        '<div class="col-stats">' + AI.escapeHtml(stats) + '</div>' + extra + '</div>';
    }).join('');
  }

  function renderWorkspace() {
    if (!state.current) {
      el('dp-empty').hidden = false;
      el('dp-workspace').hidden = true;
      el('dp-insights').innerHTML = '';
      return;
    }
    const item = state.current;
    const profile = item.profile || {};
    el('dp-empty').hidden = true;
    el('dp-workspace').hidden = false;
    el('dp-title').textContent = item.title || item.filename || '未命名数据集';
    el('dp-meta').textContent = item.rows.toLocaleString('zh-CN') + ' 行 × ' + item.columns + ' 列 · ' +
      String(item.file_type || '').toUpperCase() + ' · ' + AI.fileSize(item.bytes) + ' · ' + (item.created_at || '').slice(0, 10);
    renderKpis(profile);
    renderColumns(profile.column_details || []);
    el('dp-insights').innerHTML = '<h4>自动体检</h4>' + (profile.insights || []).map(function (line) {
      return '<div class="insight-item">' + AI.escapeHtml(line) + '</div>';
    }).join('');
    const suggestions = state.detail && state.detail.suggestions ? state.detail.suggestions : [];
    el('dp-suggestions').innerHTML = suggestions.map(function (item, index) {
      return '<button class="suggestion" type="button" data-index="' + index + '"><span>' + AI.escapeHtml(item.tag || '分析') + '</span>' + AI.escapeHtml(item.question) + '</button>';
    }).join('');
    el('dp-question').value = '';
    el('dp-result').hidden = true;
    el('dp-analysis-empty').hidden = false;
    el('dp-analysis-empty').textContent = AI.hasProvider()
      ? '点击一个建议问题，或者用上面的话直接问这张表。结果会显示在这里。'
      : '选一个建议问题，或在连接模型后直接输入你的问题。结果会显示在这里：一句结论、一张图、一份可以展开的明细表。';
    updateModeAndHint();
  }

  function showAnalysisMessage(message) {
    el('dp-analysis-empty').hidden = false;
    el('dp-analysis-empty').textContent = message;
  }

  async function askInPlainLanguage() {
    if (state.busy) return;
    if (!state.current) { AI.toast('请先选择或上传一份数据。', 'error'); return; }
    const question = el('dp-question').value.trim();
    if (!question) { el('dp-question').focus(); return; }
    if (!AI.hasProvider()) {
      AI.toast('自然语言问表需要先连接模型。也可以直接点上面的建议问题（离线可算）。', 'error', 5200);
      showAnalysisMessage('还没有连接模型。点击右上角「连接模型」填写 Base URL 和模型名称；或者直接点上面的建议问题，它们使用预置计划，离线也能计算。');
      return;
    }
    await runRequest({ dataset_id: state.current.id, question: question, provider: AI.providerForRequest() }, question, true);
  }

  async function runRequest(payload, label, clearOnSuccess) {
    if (state.busy || !state.current) return;
    state.busy = true;
    el('dp-ask').disabled = true;
    el('dp-result').hidden = true;
    showAnalysisMessage('正在计算：' + (label || '分析') + ' …');
    try {
      const result = await AI.api('/api/dataprism/run', { method: 'POST', json: payload });
      state.result = result;
      renderResult(result);
      if (clearOnSuccess) el('dp-question').value = '';
    } catch (error) {
      showAnalysisMessage('这次没有完成分析：' + error.message);
      AI.toast(error.message, 'error', 6000);
    } finally {
      state.busy = false;
      el('dp-ask').disabled = false;
      updateModeAndHint();
    }
  }

  // ---------------------------------------------------------------------
  // SVG charts — intentionally dependency-free and drawn from computed rows.

  function color(name, fallback) {
    const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return value || fallback;
  }

  function esc(value) { return AI.escapeHtml(value == null ? '' : value); }

  function shorten(text, max) {
    const value = String(text == null ? '' : text);
    return value.length > max ? value.slice(0, max - 1) + '…' : value;
  }

  function compactNumber(value) {
    if (!isFinite(value)) return '—';
    if (Math.abs(value) < 10000) return AI.fmtNumber(value);
    try { return new Intl.NumberFormat('zh-CN', { notation: 'compact', maximumFractionDigits: 1 }).format(value); }
    catch (error) { return AI.fmtNumber(value); }
  }

  function ticksFor(min, max, count) {
    if (min === max) { min = Math.min(0, min); max = Math.max(1, max); }
    const span = max - min;
    const raw = span / (count || 4);
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const norm = raw / mag;
    const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10) * mag;
    const start = Math.floor(min / step) * step;
    const end = Math.ceil(max / step) * step;
    const ticks = [];
    for (let value = start; value <= end + step * 0.5; value += step) ticks.push(Number(value.toFixed(10)));
    return { min: start, max: end, ticks: ticks };
  }

  function chartStrings(rows) {
    return rows.map(function (row) { return { x: String(row[0]), y: Number(row[1]) }; }).filter(function (row) { return isFinite(row.y); });
  }

  function svgGrid(ticks, y, left, right, ink, line, fontSize) {
    let out = '';
    ticks.ticks.forEach(function (tick) {
      const yy = y(tick);
      out += '<line x1="' + left + '" x2="' + right + '" y1="' + yy + '" y2="' + yy + '" stroke="' + line + '" stroke-width="1" opacity=".7"/>';
      out += '<text x="' + (left - 9) + '" y="' + (yy + 3.5) + '" text-anchor="end" font-size="' + (fontSize || 10) + '" fill="' + ink + '" opacity=".56">' + esc(compactNumber(tick)) + '</text>';
    });
    return out;
  }

  function renderBarChart(rows) {
    const accent = color('--accent', '#e5532e');
    const accent2 = color('--accent-2', '#1f6f5b');
    const inkColor = color('--ink', '#14201b');
    const muted = color('--muted', '#6e7168');
    const line = color('--line', '#d8d1c2');
    const n = rows.length;
    const values = rows.map(function (r) { return r.y; });
    const rawMin = Math.min(0, Math.min.apply(null, values));
    const rawMax = Math.max(0, Math.max.apply(null, values));
    const nice = ticksFor(rawMin, rawMax, 4);
    if (n > 7) {
      const W = 900, rowH = 31, top = 18, labelW = 170, rightPad = 74;
      const H = Math.max(240, top + n * rowH + 38);
      const px0 = labelW + 18, px1 = W - rightPad;
      const y = function (v) { return W * 0 + (v - nice.min) / (nice.max - nice.min) * (px1 - px0) + px0; };
      let out = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="条形图">';
      nice.ticks.forEach(function (tick) {
        const xx = y(tick);
        out += '<line x1="' + xx + '" x2="' + xx + '" y1="' + top + '" y2="' + (H - 25) + '" stroke="' + line + '" stroke-width="1" opacity=".7"/>';
        out += '<text x="' + xx + '" y="' + (H - 7) + '" text-anchor="middle" font-size="9.5" fill="' + muted + '">' + esc(compactNumber(tick)) + '</text>';
      });
      rows.forEach(function (row, index) {
        const yy = top + index * rowH;
        const zero = y(0);
        const xv = y(row.y);
        const left = Math.min(zero, xv), width = Math.max(1, Math.abs(xv - zero));
        const fill = index === 0 ? accent : accent2;
        out += '<text x="' + (labelW) + '" y="' + (yy + 19) + '" text-anchor="end" font-size="11" fill="' + inkColor + '">' + esc(shorten(row.x, 17)) + '</text>';
        out += '<rect x="' + left + '" y="' + (yy + 5) + '" width="' + width + '" height="17" rx="4" fill="' + fill + '" opacity="' + (index === 0 ? '.95' : '.78') + '"><title>' + esc(row.x + '：' + AI.fmtNumber(row.y)) + '</title></rect>';
        out += '<text x="' + (left + width + 8) + '" y="' + (yy + 18) + '" font-size="11" font-weight="700" fill="' + inkColor + '">' + esc(AI.fmtNumber(row.y)) + '</text>';
      });
      out += '</svg>';
      return out;
    }
    const W = 900, H = 365, margin = { left: 66, right: 24, top: 26, bottom: 58 };
    const plotW = W - margin.left - margin.right, plotH = H - margin.top - margin.bottom;
    const y = function (v) { return margin.top + (nice.max - v) / (nice.max - nice.min) * plotH; };
    const slot = plotW / Math.max(1, n);
    const barW = Math.max(18, Math.min(67, slot * 0.55));
    let out = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="柱状图">';
    out += svgGrid(nice, y, margin.left, W - margin.right, inkColor, line);
    const zeroY = y(0);
    rows.forEach(function (row, index) {
      const cx = margin.left + slot * (index + 0.5);
      const topY = Math.min(zeroY, y(row.y));
      const h = Math.max(1, Math.abs(y(row.y) - zeroY));
      const fill = index === 0 && row.y === Math.max.apply(null, values) ? accent : accent2;
      out += '<rect x="' + (cx - barW / 2) + '" y="' + topY + '" width="' + barW + '" height="' + h + '" rx="4" fill="' + fill + '" opacity=".92"><title>' + esc(row.x + '：' + AI.fmtNumber(row.y)) + '</title></rect>';
      out += '<text x="' + cx + '" y="' + (row.y >= 0 ? topY - 7 : topY + h + 13) + '" text-anchor="middle" font-size="10.5" font-weight="700" fill="' + inkColor + '">' + esc(AI.fmtNumber(row.y)) + '</text>';
      out += '<text x="' + cx + '" y="' + (H - 30) + '" text-anchor="middle" font-size="10.5" fill="' + inkColor + '">' + esc(shorten(row.x, n > 5 ? 6 : 9)) + '</text>';
    });
    out += '</svg>';
    return out;
  }

  function renderLineChart(rows) {
    const accent = color('--accent', '#e5532e');
    const inkColor = color('--ink', '#14201b');
    const muted = color('--muted', '#6e7168');
    const line = color('--line', '#d8d1c2');
    const n = rows.length;
    const W = 900, H = 365, margin = { left: 68, right: 26, top: 28, bottom: 54 };
    const plotW = W - margin.left - margin.right, plotH = H - margin.top - margin.bottom;
    const values = rows.map(function (r) { return r.y; });
    const rawMin = Math.min.apply(null, values), rawMax = Math.max.apply(null, values);
    const nice = ticksFor(rawMin === rawMax ? rawMin - 1 : rawMin, rawMax === rawMin ? rawMax + 1 : rawMax, 4);
    const x = function (i) { return margin.left + (n <= 1 ? plotW / 2 : plotW * i / (n - 1)); };
    const y = function (v) { return margin.top + (nice.max - v) / (nice.max - nice.min) * plotH; };
    let out = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="折线图">';
    out += svgGrid(nice, y, margin.left, W - margin.right, inkColor, line);
    const points = rows.map(function (row, i) { return [x(i), y(row.y)]; });
    const zeroY = y(Math.max(nice.min, Math.min(nice.max, 0)));
    let area = 'M ' + points[0][0] + ' ' + zeroY;
    points.forEach(function (p) { area += ' L ' + p[0] + ' ' + p[1]; });
    area += ' L ' + points[points.length - 1][0] + ' ' + zeroY + ' Z';
    out += '<path d="' + area + '" fill="' + accent + '" opacity=".075"/>';
    out += '<polyline fill="none" stroke="' + accent + '" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round" points="' + points.map(function (p) { return p[0] + ',' + p[1]; }).join(' ') + '"/>';
    const step = Math.max(1, Math.ceil(n / 8));
    const labelIndexes = new Set();
    for (let i = 0; i < n; i += step) labelIndexes.add(i);
    labelIndexes.add(n - 1);
    labelIndexes.forEach(function (i) {
      out += '<text x="' + x(i) + '" y="' + (H - 26) + '" text-anchor="middle" font-size="9.5" fill="' + muted + '">' + esc(shorten(rows[i].x, 9)) + '</text>';
    });
    let peak = 0;
    for (let i = 1; i < n; i++) if (values[i] > values[peak]) peak = i;
    points.forEach(function (p, i) {
      out += '<circle cx="' + p[0] + '" cy="' + p[1] + '" r="' + (i === peak ? '4.6' : '3.2') + '" fill="' + (i === peak ? accent : '#fffdf8') + '" stroke="' + accent + '" stroke-width="1.8"><title>' + esc(rows[i].x + '：' + AI.fmtNumber(values[i])) + '</title></circle>';
    });
    if (n) out += '<text x="' + (x(peak) + 8) + '" y="' + (points[peak][1] - 11) + '" font-size="10.5" font-weight="700" fill="' + inkColor + '">峰值 ' + esc(AI.fmtNumber(values[peak])) + '</text>';
    out += '</svg>';
    return out;
  }

  function renderPieChart(rows) {
    const total = rows.reduce(function (sum, row) { return sum + row.y; }, 0);
    if (total <= 0 || rows.some(function (row) { return row.y < 0; })) return renderBarChart(rows);
    const palette = [color('--accent', '#e5532e'), color('--accent-2', '#1f6f5b'), '#b18458', '#507c9b', '#9f6a8e', '#7f8c52', '#c7a03e', '#6b7470'];
    const inkColor = color('--ink', '#14201b');
    const muted = color('--muted', '#6e7168');
    const W = 900, H = 360, cx = 240, cy = 178, r = 128, ir = 73;
    let angle = -Math.PI / 2;
    let out = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="环形图">';
    rows.forEach(function (row, index) {
      const fraction = row.y / total;
      const end = angle + fraction * Math.PI * 2;
      const fill = palette[index % palette.length];
      if (fraction >= 0.9999) {
        out += '<circle cx="' + cx + '" cy="' + cy + '" r="' + ((r + ir) / 2) + '" fill="none" stroke="' + fill + '" stroke-width="' + (r - ir) + '"><title>' + esc(row.x + '：' + AI.fmtNumber(row.y)) + '</title></circle>';
      } else if (fraction > 0) {
        const x1 = cx + r * Math.cos(angle), y1 = cy + r * Math.sin(angle);
        const x2 = cx + r * Math.cos(end), y2 = cy + r * Math.sin(end);
        const x3 = cx + ir * Math.cos(end), y3 = cy + ir * Math.sin(end);
        const x4 = cx + ir * Math.cos(angle), y4 = cy + ir * Math.sin(angle);
        const large = fraction > 0.5 ? 1 : 0;
        const d = 'M ' + x1 + ' ' + y1 + ' A ' + r + ' ' + r + ' 0 ' + large + ' 1 ' + x2 + ' ' + y2 +
          ' L ' + x3 + ' ' + y3 + ' A ' + ir + ' ' + ir + ' 0 ' + large + ' 0 ' + x4 + ' ' + y4 + ' Z';
        out += '<path d="' + d + '" fill="' + fill + '" stroke="#fffdf8" stroke-width="2"><title>' + esc(row.x + '：' + AI.fmtNumber(row.y) + '（' + (fraction * 100).toFixed(1) + '%）') + '</title></path>';
      }
      angle = end;
      const ly = 72 + index * 31;
      out += '<rect x="480" y="' + (ly - 10) + '" width="12" height="12" rx="3" fill="' + fill + '"/>';
      out += '<text x="503" y="' + ly + '" font-size="12" fill="' + inkColor + '">' + esc(shorten(row.x, 18)) + '</text>';
      out += '<text x="865" y="' + ly + '" text-anchor="end" font-size="11.5" fill="' + muted + '">' + esc(AI.fmtNumber(row.y)) + ' · ' + (fraction * 100).toFixed(1) + '%</text>';
    });
    out += '<circle cx="' + cx + '" cy="' + cy + '" r="' + ir + '" fill="#fffdf8"/>';
    out += '<text x="' + cx + '" y="' + (cy - 5) + '" text-anchor="middle" font-size="10" fill="' + muted + '">合计</text>';
    out += '<text x="' + cx + '" y="' + (cy + 22) + '" text-anchor="middle" font-size="21" font-weight="700" fill="' + inkColor + '">' + esc(compactNumber(total)) + '</text>';
    out += '</svg>';
    return out;
  }

  function renderChart(result) {
    const wrap = el('dp-chart');
    const type = result.chart && result.chart.type;
    const rows = chartStrings(result.rows || []);
    if (type === 'kpi') {
      wrap.innerHTML = '<div class="kpi-viz"><div class="kpi-viz-small">' + esc(result.chart.label || '指标') + '</div>' +
        '<div class="kpi-viz-value">' + esc(AI.fmtNumber(Number(result.chart.value))) + '</div>' +
        '<div class="kpi-viz-line"></div><div class="kpi-viz-note">由本地 pandas 根据当前筛选直接计算</div></div>';
      return;
    }
    if (!rows.length) { wrap.innerHTML = '<div class="chart-empty">这个结果没有可以画图的数据。</div>'; return; }
    if (type === 'line') { wrap.innerHTML = renderLineChart(rows); return; }
    if (type === 'pie') { wrap.innerHTML = renderPieChart(rows); return; }
    if (type === 'bar') { wrap.innerHTML = renderBarChart(rows); return; }
    wrap.innerHTML = '<div class="chart-empty">此结果以明细表格展示，见下方。</div>';
  }

  function renderTable(result) {
    const wrap = el('dp-table-wrap');
    if (!result.columns || !result.columns.length || !result.rows || !result.rows.length) {
      wrap.hidden = true; el('dp-table').innerHTML = ''; return;
    }
    let html = '<table class="data-table"><thead><tr>' + result.columns.map(function (col) { return '<th>' + esc(col) + '</th>'; }).join('') + '</tr></thead><tbody>';
    result.rows.forEach(function (row) {
      html += '<tr>' + row.map(function (value, index) {
        if (index === 0) return '<td>' + esc(value) + '</td>';
        return '<td>' + (typeof value === 'number' ? esc(AI.fmtNumber(value)) : esc(value == null ? '—' : value)) + '</td>';
      }).join('') + '</tr>';
    });
    html += '</tbody></table>';
    el('dp-table').innerHTML = html;
    wrap.hidden = false;
    wrap.open = result.chart && result.chart.type === 'table';
  }

  function renderResult(result) {
    el('dp-analysis-empty').hidden = true;
    el('dp-result').hidden = false;
    el('dp-result-title').textContent = result.title || '分析结果';
    let why = result.explanation || '';
    if (result.plan && result.plan.explanation) why += ' ' + result.plan.explanation;
    el('dp-result-why').textContent = why;
    el('dp-answer').textContent = result.answer || '';
    renderChart(result);
    renderTable(result);
    const type = result.chart && result.chart.type;
    el('dp-result-count').textContent = type === 'kpi'
      ? '单值结果 · 本地真实计算'
      : '共 ' + (result.total_groups || result.rows.length) + ' 组 · 图中展示 ' + result.rows.length + ' 组' + (result.total_groups > result.rows.length ? '（已截取）' : '');
    if (window.innerWidth < 900) el('dp-result').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  async function copyConclusion() {
    if (!state.result) return;
    const ok = await AI.copyText(state.result.answer + (state.result.explanation ? '\n\n分析口径：' + state.result.explanation : ''));
    AI.toast(ok ? '结论已复制到剪贴板。' : '复制失败，可以手动选中文字。');
  }

  document.addEventListener('DOMContentLoaded', init);
})();
