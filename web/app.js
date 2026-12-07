(() => {
  // Tauri 2 uses tauri://localhost on some platforms and http://tauri.localhost on Windows.
  const isTauriHost = ['tauri:', 'file:'].includes(window.location.protocol) || window.location.hostname === 'tauri.localhost';
  const API_BASE = isTauriHost ? 'http://127.0.0.1:8765' : '';
  const $ = (id) => document.getElementById(id);
  const state = {
    providers: {}, mode: 'sql', sourceMode: 'combined', analysis: null, metadata: null,
    schema: null, ddl: '', proposedDdl: '', proposedSchema: null, generationRules: {}, compilation: null, approved: false,
    aiAnalysis: null, aiMetadata: null, generation: null,
    validation: null, validationDetails: [], validationSearch: '', validationStatus: 'all',
    issues: [], overallStatus: null, metrics: null,
    businessRulesAvailable: false, businessRulesEnabled: true, page: 'welcome',
    reviewId: null, inputFingerprint: null, approvalId: null,
    workflowMode: null, selectedSuggestionIds: [], supportBlockers: [], schemaConsistencyIssues: [], sourceAlignment: null,
    originalDdl: '', improvementDraft: null, preserveOriginalOnNextPrepare: false
  };
  let selectedSchemaTable = null;
  let schemaInspectorTrigger = null;

  const labels = {dashboard:'لوحة التحكم',source:'مصدر المخطط',review:'مراجعة المخطط','schema-map':'مستكشف المخطط',generation:'إعداد التوليد',results:'النتائج والتحقق',export:'مركز التصدير'};

  const themeToggle = $('theme-toggle');
  const welcomeThemeToggle = $('welcome-theme-toggle');
  const themeMeta = document.querySelector('meta[name="theme-color"]');

  function iconSvg(name, size = 18) {
    const paths = {
      sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/>',
      moon:'<path d="M20.8 13A8.6 8.6 0 0 1 11 3.2 8.8 8.8 0 1 0 20.8 13Z"/>',
      database:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
      table:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 10v10m6-10v10"/>',
      search:'<circle cx="10.8" cy="10.8" r="6.3"/><path d="m16 16 4 4"/>',
      info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/>',
      eye:'<path d="M2.5 12s3.4-6 9.5-6 9.5 6 9.5 6-3.4 6-9.5 6-9.5-6-9.5-6Z"/><circle cx="12" cy="12" r="2.7"/>',
      eyeOff:'<path d="m3 3 18 18M10.6 6.2A10.8 10.8 0 0 1 12 6c6.1 0 9.5 6 9.5 6a16 16 0 0 1-3 3.6M6.2 6.8C3.8 8.3 2.5 12 2.5 12s3.4 6 9.5 6c1.1 0 2.1-.2 3-.5"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
      check:'<path d="m5 12 4.2 4.2L19 6.5"/>',
      alert:'<path d="M12 3 2.8 19h18.4L12 3Z"/><path d="M12 9v4m0 3h.01"/>',
      loader:'<path d="M20.5 12a8.5 8.5 0 1 1-2.5-6"/>'
    };
    return '<svg class="ui-icon" viewBox="0 0 24 24" width="' + size + '" height="' + size + '" aria-hidden="true" focusable="false">' + (paths[name] || paths.info) + '</svg>';
  }
  function readInitialTheme() {
    let saved = null;
    try { saved = window.localStorage.getItem('tawleed-theme'); } catch (_) {}
    if (saved === 'light' || saved === 'dark') return saved;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  function applyTheme(theme, persist = false) {
    const selected = theme === 'dark' ? 'dark' : 'light';
    const dark = selected === 'dark';
    document.documentElement.dataset.theme = selected;
    document.documentElement.style.colorScheme = selected;
    if (themeMeta) themeMeta.setAttribute('content', dark ? '#171C18' : '#F4F1E9');
    [themeToggle, welcomeThemeToggle].filter(Boolean).forEach(toggle => {
      toggle.setAttribute('aria-pressed', String(dark));
      toggle.setAttribute('aria-label', dark ? 'تفعيل الوضع الفاتح' : 'تفعيل الوضع الداكن');
      const actionLabel = dark ? 'الوضع الفاتح' : 'الوضع الداكن';
      toggle.innerHTML = iconSvg(dark ? 'sun' : 'moon', 18) + '<span class="theme-toggle-label">' + actionLabel + '</span>';
      toggle.setAttribute('title', dark ? 'التبديل إلى الوضع الفاتح' : 'التبديل إلى الوضع الداكن');
    });
    if (persist) { try { window.localStorage.setItem('tawleed-theme', selected); } catch (_) {} }
  }
  function toggleTheme() { applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark', true); }
  applyTheme(readInitialTheme());
  themeToggle.addEventListener('click', toggleTheme);
  if (welcomeThemeToggle) welcomeThemeToggle.addEventListener('click', toggleTheme);

  function enterWorkspace() {
    $('page-welcome').hidden = true;
    $('workspace-shell').hidden = false;
    $('skip-link').setAttribute('href', '#app-main');
    setPage('source');
    $('api-key').focus({preventScroll:true});
  }
  function setSourceMode(mode, focusField = false) {
    const selected = ['sql','ai','combined'].includes(mode) ? mode : 'combined';
    state.sourceMode = selected;
    const grid = document.querySelector('.source-grid');
    if (grid) grid.dataset.mode = selected;
    document.querySelectorAll('[data-source-mode]').forEach(button => {
      const active = button.dataset.sourceMode === selected;
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    const hints = {
      sql:'أدخل SQL موجودًا أو ارفع ملفًا. يفحصه المحلل المحلي ثم يراجعه الذكاء الاصطناعي ويطابق التحليل مع البنية الفعلية.',
      ai:'صف النظام ومتطلباته. ينشئ الذكاء الاصطناعي مخططًا مقترحًا، ويوضح الافتراضات ويعرض تحسينات اختيارية.',
      combined:'أدخل الوصف وSQL معًا. يظل SQL مرجع البنية، ويقارن AI المتطلبات به ويعرض الافتراضات والتوصيات.'
    };
    $('source-mode-hint').textContent = hints[selected];
    const descriptionNote = $('description-mode-note');
    if (descriptionNote) descriptionNote.textContent = selected === 'sql'
      ? 'لا يلزم وصف النظام في هذا المسار'
      : selected === 'ai' ? 'أدخل وصف النظام لبناء المخطط' : 'أدخل الوصف وSQL لمقارنة المتطلبات بالبنية';
    if (focusField) $(selected === 'ai' ? 'description' : selected === 'sql' ? 'ddl' : 'description').focus();
  }
  function setReviewTab(name) {
    const selected = ['overview','tables','relations','rules','assumptions','sql'].includes(name) ? name : 'overview';
    document.querySelectorAll('[data-review-tab]').forEach(button => {
      const active = button.dataset.reviewTab === selected;
      button.classList.toggle('active', active);
      button.setAttribute('aria-selected', String(active));
      button.tabIndex = active ? 0 : -1;
    });
    document.querySelectorAll('[data-review-panel]').forEach(panel => {
      const active = panel.dataset.reviewPanel === selected;
      panel.classList.toggle('active', active);
      panel.setAttribute('aria-hidden', String(!active));
    });
  }
  setSourceMode('combined');


  async function api(path, options = {}) {
    const response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: { ...(options.body ? {'Content-Type':'application/json'} : {}), ...(options.headers || {}) }
    });
    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      try { const body = await response.json(); message = body.detail || body.message || message; } catch (_) {}
      const error = new Error(typeof message === 'string' ? message : `HTTP ${response.status}`);
      error.status = response.status;
      throw error;
    }
    const type = response.headers.get('content-type') || '';
    return type.includes('application/zip') ? response.blob() : response.json();
  }
  function toast(message, success = false) {
    const el = $('toast'); el.textContent = message; el.hidden = false; el.classList.toggle('ok', success);
    window.clearTimeout(toast._timer); toast._timer = window.setTimeout(() => { el.hidden = true; }, 6500);
  }
  function esc(value) { return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
  function pretty(value) { return JSON.stringify(value, null, 2); }
  function setPage(name) {
    if (name === 'review' && !state.schema && !state.analysis) { toast('أدخل مصدر المخطط وحلّله أولاً.'); return; }
    if (['generation','export'].includes(name) && !state.approved) { toast('اعتمد المخطط أولاً قبل الانتقال إلى التوليد.'); return; }
    if (name === 'schema-map' && !state.schema) { toast('اعتمد المخطط أولاً حتى تتوفر بنية الجداول والعلاقات.'); return; }
    if (['results','export'].includes(name) && !state.generation) { toast('نفّذ التوليد والتحقق أولاً.'); return; }
    state.page = name;
    document.querySelectorAll('.page').forEach(node => node.classList.toggle('active', node.id === 'page-' + name));
    document.querySelectorAll('.nav-item').forEach(node => {
      const active = node.dataset.step === name;
      node.classList.toggle('active', active);
      if (active) node.setAttribute('aria-current', 'page'); else node.removeAttribute('aria-current');
    });
    $('page-title').textContent = labels[name] || name;
    $('breadcrumb-current').textContent = labels[name] || name;
    window.scrollTo({top:0,behavior:'smooth'});
    if (name === 'dashboard') updateDashboard();
    if (name === 'generation') renderGenerationSetup();
    if (name === 'results') renderResults();
    if (name === 'schema-map') renderSchemaMap();
  }
  document.querySelectorAll('.nav-item').forEach(btn => btn.addEventListener('click', () => setPage(btn.dataset.step)));
  document.addEventListener('click', event => {
    const target = event.target instanceof Element ? event.target : null;
    if (!target) return;
    const enter = target.closest('[data-enter-workspace]');
    if (enter) { enterWorkspace(); return; }
    const sourceModeButton = target.closest('[data-source-mode]');
    if (sourceModeButton) { setSourceMode(sourceModeButton.dataset.sourceMode, true); return; }
    const reviewTab = target.closest('[data-review-tab]');
    if (reviewTab) { setReviewTab(reviewTab.dataset.reviewTab); return; }
    const start = target.closest('[data-dashboard-start]');
    if (start) {
      const mode = start.dataset.dashboardStart;
      setSourceMode(mode === 'ai' ? 'ai' : 'sql');
      setPage('source');
      if (!$('api-key').value.trim()) $('api-key').focus();
      else $(mode === 'ai' ? 'description' : 'ddl').focus();
      return;
    }
    const proceed = target.closest('[data-dashboard-continue]');
    if (proceed) { setPage(getNextPage()); return; }
    const goto = target.closest('[data-goto]');
    if (goto) { setPage(goto.dataset.goto); return; }
    const schemaCard = target.closest('[data-schema-table]');
    if (schemaCard) { openSchemaInspector(schemaCard.dataset.schemaTable, schemaCard); return; }
  });
  document.addEventListener('keydown', event => {
    const currentTab = event.target instanceof Element ? event.target.closest('[data-review-tab]') : null;
    if (!currentTab) return;
    const tabs = [...document.querySelectorAll('[data-review-tab]')];
    const currentIndex = tabs.indexOf(currentTab);
    if (currentIndex < 0) return;
    const rtl = getComputedStyle(document.documentElement).direction === 'rtl';
    let nextIndex = currentIndex;
    if (event.key === 'ArrowRight') nextIndex = (currentIndex + (rtl ? -1 : 1) + tabs.length) % tabs.length;
    else if (event.key === 'ArrowLeft') nextIndex = (currentIndex + (rtl ? 1 : -1) + tabs.length) % tabs.length;
    else if (event.key === 'Home') nextIndex = 0;
    else if (event.key === 'End') nextIndex = tabs.length - 1;
    else return;
    event.preventDefault();
    const nextTab = tabs[nextIndex];
    setReviewTab(nextTab.dataset.reviewTab);
    nextTab.focus();
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    const card = event.target instanceof Element ? event.target.closest('[data-schema-table][role="button"]') : null;
    if (!card) return;
    event.preventDefault();
    openSchemaInspector(card.dataset.schemaTable, card);
  });
  $('sidebar-new-workspace').addEventListener('click', () => $('reset-workspace').click());
  $('schema-map-search').addEventListener('input', renderSchemaMap);


  function getNextPage() {
    if (!state.schema && !state.analysis) return 'source';
    if (!state.approved) return 'review';
    if (!state.generation) return 'generation';
    return 'results';
  }

  function updateDashboard() {
    const schemaTables = Object.values(state.schema?.tables || {});
    const analysisTables = Array.isArray(state.analysis?.tables) ? state.analysis.tables : [];
    const hasSource = Boolean(state.schema || state.analysis);
    const tables = schemaTables.length ? schemaTables : analysisTables.map(item => ({
      name:item.name, columns:item.columns || [],
      foreign_keys:(state.analysis?.relationships || []).filter(rel => rel.source_table === item.name)
    }));
    const relationships = state.schema ? schemaTables.reduce((count, table) => count + (table.foreign_keys || []).length, 0) : (state.analysis?.relationships || []).length;
    const columns = tables.reduce((count, table) => count + (table.columns || []).length, 0);
    const stage = !hasSource ? 'لم تبدأ بعد' : state.generation ? 'اكتمل التوليد' : state.approved ? 'المخطط معتمد' : 'المخطط جاهز للمراجعة';
    const note = !hasSource ? 'ابدأ بإعداد مزود الذكاء الاصطناعي ومفتاح API' : state.generation ? 'نتائج التحقق متاحة للمراجعة' : state.approved ? 'يمكنك ضبط إعدادات التوليد' : 'راجع بنية الجداول قبل الاعتماد';
    $('dashboard-stage').textContent = stage;
    const aiReminder = $('dashboard-ai-required-note');
    const aiReady = isAISetupReady();
    if (aiReminder) aiReminder.hidden = aiReady;
    document.querySelectorAll('[data-dashboard-start]').forEach(button => { button.disabled = !aiReady; });
    $('dashboard-stage-note').textContent = note;
    $('dashboard-tables').textContent = hasSource ? tables.length.toLocaleString('en-US') : '—';
    $('dashboard-tables-note').textContent = hasSource ? columns.toLocaleString('en-US') + ' عمود في المخطط' : 'تظهر بعد تحليل المخطط';
    const validRecords = state.metrics?.valid_records;
    $('dashboard-records').textContent = Number.isFinite(validRecords) ? Number(validRecords).toLocaleString('en-US') : '—';
    $('dashboard-records-note').textContent = state.generation ? 'سجلات طبيعية تم توليدها' : 'لم يتم تشغيل التوليد';
    $('dashboard-relationships').textContent = hasSource ? relationships.toLocaleString('en-US') : '—';
    const continueButton = document.querySelector('[data-dashboard-continue]');
    if (continueButton) {
      const next = getNextPage();
      const nextLabels = {source:'ابدأ بإدخال المخطط',review:'تابع إلى مراجعة المخطط',generation:'تابع إلى إعداد التوليد',results:'اعرض نتائج التحقق'};
      continueButton.innerHTML = (next === 'source' ? 'ابدأ الآن' : 'متابعة العمل') + ' <span aria-hidden="true">←</span>';
      continueButton.setAttribute('aria-label', nextLabels[next] || 'متابعة العمل');
    }
    const list = $('dashboard-schema-list');
    if (!tables.length) {
      list.innerHTML = '<div class="dashboard-empty"><span class="empty-illustration">' + iconSvg('database',22) + '</span><b>لا يوجد مخطط بعد</b><small>ابدأ بتحليل SQL أو وصف النظام لتظهر هنا الجداول والعلاقات.</small><button type="button" class="text-action" data-goto="source">إضافة مخطط ←</button></div>';
    } else {
      list.innerHTML = tables.slice(0, 5).map((table, index) => {
        const name = esc(table.name || 'table_' + (index + 1));
        const count = (table.columns || []).length;
        const fkCount = (table.foreign_keys || []).length;
        return '<div class="dashboard-schema-row"><span class="schema-row-index">' + String(index + 1).padStart(2,'0') + '</span><span class="schema-row-table"><b dir="ltr">' + name + '</b><small>' + count + ' عمود</small></span><span class="schema-row-relations">' + fkCount + ' FK</span></div>';
      }).join('') + (tables.length > 5 ? '<button type="button" class="text-action dashboard-view-all" data-goto="schema-map">عرض ' + (tables.length - 5) + ' جداول إضافية ←</button>' : '');
    }
  }

  function renderSchemaMap() {
    const tables = Object.values(state.schema?.tables || {});
    const columnCount = tables.reduce((count, table) => count + (table.columns || []).length, 0);
    const relations = [];
    tables.forEach(table => (table.foreign_keys || []).forEach(rel => relations.push({
      table: table.name,
      column: rel.column,
      target: rel.referenced_table,
      targetColumn: rel.referenced_column
    })));

    $('schema-map-table-count').textContent = tables.length.toLocaleString('en-US');
    $('schema-map-column-count').textContent = columnCount.toLocaleString('en-US');
    $('schema-map-relation-count').textContent = relations.length.toLocaleString('en-US');

    const query = $('schema-map-search').value.trim().toLowerCase();
    const matchingTables = tables.filter(table =>
      !query ||
      String(table.name || '').toLowerCase().includes(query) ||
      (table.columns || []).some(col => String(col.name || '').toLowerCase().includes(query))
    );
    const matchingNames = new Set(matchingTables.map(table => table.name));
    const visibleNames = new Set(matchingNames);

    // Keep directly related tables visible so a search result retains its relationship context.
    if (query) {
      relations.forEach(rel => {
        if (matchingNames.has(rel.table)) visibleNames.add(rel.target);
        if (matchingNames.has(rel.target)) visibleNames.add(rel.table);
      });
    }

    const visibleTables = tables.filter(table => visibleNames.has(table.name));
    const visibleRelations = query
      ? relations.filter(rel => matchingNames.has(rel.table) || matchingNames.has(rel.target))
      : relations;
    const canvas = $('schema-map-canvas');

    $('schema-map-filter-note').textContent = query
      ? (matchingTables.length
          ? 'نتائج البحث: ' + matchingTables.length + ' جدول، مع إظهار الجداول المرتبطة مباشرةً لتوضيح السياق.'
          : 'لا توجد جداول أو أعمدة مطابقة لعبارة البحث.')
      : 'يعرض جميع الجداول (' + tables.length + ') والعلاقات (' + relations.length + ') في المخطط.';

    if (selectedSchemaTable && !visibleNames.has(selectedSchemaTable)) {
      selectedSchemaTable = null;
      schemaInspectorTrigger = null;
      $('schema-table-inspector').hidden = true;
    }

    if (!tables.length) {
      canvas.innerHTML = '<div class="dashboard-empty"><span class="empty-illustration">' + iconSvg('database',22) + '</span><b>لا يوجد مخطط لاستكشافه</b><small>حلّل واعتمد مخططًا أولًا حتى تظهر الجداول والعلاقات هنا.</small><button type="button" class="button button-primary button-small" data-goto="source">إضافة مخطط</button></div>';
    } else if (!matchingTables.length) {
      canvas.innerHTML = '<div class="dashboard-empty"><span class="empty-illustration">' + iconSvg('search',22) + '</span><b>لا توجد نتائج مطابقة</b><small>جرّب اسم جدول أو عمود آخر.</small></div>';
    } else {
      canvas.innerHTML = '<svg class="schema-relationship-layer" aria-hidden="true"></svg>' + visibleTables.map((table, index) => {
        const foreignKeys = table.foreign_keys || [];
        const incomingCount = relations.filter(rel => rel.target === table.name).length;
        const fkColumns = new Set(foreignKeys.map(rel => rel.column));
        const columns = (table.columns || []).map(col => {
          const isPk = Boolean(col.is_primary_key || col.primary_key);
          const isFk = fkColumns.has(col.name);
          const tags = (isPk ? '<span class="column-badge badge-pk">PK</span>' : '') + (isFk ? '<span class="column-badge badge-fk">FK</span>' : '');
          const nullable = col.nullable ? '<span class="column-null">NULL</span>' : '';
          return '<div class="schema-column-row"><span class="schema-column-name" dir="ltr">' + esc(col.name) + '</span><span class="schema-column-type" dir="ltr">' + esc(col.sql_type || col.type || 'UNKNOWN') + '</span><span class="schema-column-flags">' + tags + nullable + '</span></div>';
        }).join('');
        return '<article class="schema-entity-card" data-schema-table="' + esc(table.name) + '" role="button" tabindex="0" aria-controls="schema-table-inspector" aria-expanded="' + String(selectedSchemaTable === table.name) + '" aria-label="عرض تفاصيل الجدول ' + esc(table.name) + '"><header><span class="entity-card-mark">' + iconSvg('table',17) + '</span><span class="entity-card-title"><small>TABLE ' + String(index + 1).padStart(2,'0') + '</small><b dir="ltr">' + esc(table.name) + '</b></span><span class="entity-column-count">' + (table.columns || []).length + ' COLS</span></header><div class="schema-column-list">' + columns + '</div><footer><span>' + foreignKeys.length + ' صادر</span><span>' + incomingCount + ' وارد</span></footer></article>';
      }).join('');
    }

    $('schema-map-relations').innerHTML = visibleRelations.length ? visibleRelations.map((rel,index) =>
      '<div class="relationship-row"><span class="relationship-index">' + String(index + 1).padStart(2,'0') + '</span><span class="relationship-endpoint"><small>من الجدول</small><button type="button" class="relationship-table-link" data-schema-table="' + esc(rel.table) + '" aria-label="عرض تفاصيل الجدول ' + esc(rel.table) + '"><b dir="ltr">' + esc(rel.table) + '.' + esc(rel.column) + '</b></button></span><span class="relationship-connector" aria-label="يشير إلى">←</span><span class="relationship-endpoint"><small>إلى الجدول</small><button type="button" class="relationship-table-link" data-schema-table="' + esc(rel.target) + '" aria-label="عرض تفاصيل الجدول ' + esc(rel.target) + '"><b dir="ltr">' + esc(rel.target) + '.' + esc(rel.targetColumn) + '</b></button></span><span class="relationship-type">FOREIGN KEY</span></div>'
    ).join('') : '<div class="empty-state">' + (query ? 'لا توجد علاقات مرتبطة بنتائج البحث.' : 'لا توجد مفاتيح خارجية معرّفة في المخطط الحالي.') + '</div>';

    window.requestAnimationFrame(drawSchemaLinks);
  }

  function drawSchemaLinks() {
    const canvas = $('schema-map-canvas');
    const svg = canvas.querySelector('.schema-relationship-layer');
    if (!svg) return;

    const canvasRect = canvas.getBoundingClientRect();
    const width = Math.max(canvas.scrollWidth, canvas.clientWidth);
    const height = Math.max(canvas.scrollHeight, canvas.clientHeight);
    svg.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
    svg.setAttribute('width', width);
    svg.setAttribute('height', height);

    const cards = new Map([...canvas.querySelectorAll('[data-schema-table].schema-entity-card')]
      .map(card => [card.dataset.schemaTable, card]));
    const coordinate = value => Math.round(value * 10) / 10;
    const paths = [];

    Object.values(state.schema?.tables || {}).forEach(table => (table.foreign_keys || []).forEach(rel => {
      const source = cards.get(table.name);
      const target = cards.get(rel.referenced_table);
      if (!source || !target) return;

      const sourceRect = source.getBoundingClientRect();
      const targetRect = target.getBoundingClientRect();
      const a = {
        left: sourceRect.left - canvasRect.left + canvas.scrollLeft,
        top: sourceRect.top - canvasRect.top + canvas.scrollTop,
        width: sourceRect.width,
        height: sourceRect.height
      };
      const b = {
        left: targetRect.left - canvasRect.left + canvas.scrollLeft,
        top: targetRect.top - canvasRect.top + canvas.scrollTop,
        width: targetRect.width,
        height: targetRect.height
      };

      let path;
      if (source === target) {
        const startX = a.left + a.width * .72;
        const endX = a.left + a.width * .28;
        const edgeY = a.top - 7;
        const loopHeight = Math.max(34, Math.min(68, a.width * .22));
        path = 'M ' + coordinate(startX) + ' ' + coordinate(edgeY) +
          ' C ' + coordinate(startX) + ' ' + coordinate(edgeY - loopHeight) +
          ', ' + coordinate(endX) + ' ' + coordinate(edgeY - loopHeight) +
          ', ' + coordinate(endX) + ' ' + coordinate(edgeY);
      } else {
        const sourceX = a.left + a.width / 2;
        const sourceY = a.top + a.height / 2;
        const targetX = b.left + b.width / 2;
        const targetY = b.top + b.height / 2;
        const dx = targetX - sourceX;
        const dy = targetY - sourceY;

        if (Math.abs(dx) >= Math.abs(dy)) {
          const direction = dx >= 0 ? 1 : -1;
          const startX = direction > 0 ? a.left + a.width + 7 : a.left - 7;
          const endX = direction > 0 ? b.left - 7 : b.left + b.width + 7;
          const startY = sourceY;
          const endY = targetY;
          const bend = Math.max(32, Math.min(96, Math.abs(endX - startX) * .38));
          path = 'M ' + coordinate(startX) + ' ' + coordinate(startY) +
            ' C ' + coordinate(startX + bend * direction) + ' ' + coordinate(startY) +
            ', ' + coordinate(endX - bend * direction) + ' ' + coordinate(endY) +
            ', ' + coordinate(endX) + ' ' + coordinate(endY);
        } else {
          const direction = dy >= 0 ? 1 : -1;
          const startY = direction > 0 ? a.top + a.height + 7 : a.top - 7;
          const endY = direction > 0 ? b.top - 7 : b.top + b.height + 7;
          const startX = sourceX;
          const endX = targetX;
          const bend = Math.max(32, Math.min(96, Math.abs(endY - startY) * .38));
          path = 'M ' + coordinate(startX) + ' ' + coordinate(startY) +
            ' C ' + coordinate(startX) + ' ' + coordinate(startY + bend * direction) +
            ', ' + coordinate(endX) + ' ' + coordinate(endY - bend * direction) +
            ', ' + coordinate(endX) + ' ' + coordinate(endY);
        }
      }

      paths.push('<path d="' + path + '" marker-end="url(#schema-relation-arrow)"><title>' +
        esc(table.name + '.' + rel.column + ' يشير إلى ' + rel.referenced_table + '.' + rel.referenced_column) +
        '</title></path>');
    }));

    svg.innerHTML = '<defs><marker id="schema-relation-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="var(--teal)"/></marker></defs>' + paths.join('');
  }

  function openSchemaInspector(tableName, trigger = null) {
    const allTables = Object.values(state.schema?.tables || {});
    const table = allTables.find(item => item.name === tableName);
    if (!table) return;

    if (trigger && !$('schema-table-inspector').contains(trigger)) schemaInspectorTrigger = trigger;
    selectedSchemaTable = tableName;
    document.querySelectorAll('.schema-entity-card[aria-expanded]').forEach(card => {
      card.setAttribute('aria-expanded', String(card.dataset.schemaTable === tableName));
    });

    $('schema-inspector-title').textContent = table.name;
    const columns = (table.columns || []).map(column => {
      const badges = [];
      if (column.is_primary_key || column.primary_key) badges.push('PK');
      if ((table.foreign_keys || []).some(rel => rel.column === column.name)) badges.push('FK');
      if (column.nullable) badges.push('NULL');
      else if (column.nullable === false) badges.push('NOT NULL');
      return '<div class="inspector-column"><code dir="ltr">' + esc(column.name) + '</code><span dir="ltr">' +
        esc(column.sql_type || column.type || 'UNKNOWN') + (badges.length ? ' · ' + badges.join(' · ') : '') +
        '</span></div>';
    }).join('');

    const outgoing = (table.foreign_keys || []).map(rel =>
      '<div class="inspector-relation-row"><span class="inspector-relation-node" dir="ltr">' +
      esc(table.name + '.' + rel.column) + '</span><span class="inspector-relation-direction">يشير إلى</span>' +
      '<button type="button" class="inspector-relation-link" data-schema-table="' + esc(rel.referenced_table) +
      '" aria-label="فتح الجدول ' + esc(rel.referenced_table) + '">' +
      esc(rel.referenced_table + '.' + rel.referenced_column) + '</button></div>'
    ).join('');

    const incoming = [];
    allTables.forEach(sourceTable => (sourceTable.foreign_keys || []).forEach(rel => {
      if (rel.referenced_table === table.name) {
        incoming.push(
          '<div class="inspector-relation-row"><button type="button" class="inspector-relation-link" data-schema-table="' +
          esc(sourceTable.name) + '" aria-label="فتح الجدول ' + esc(sourceTable.name) + '">' +
          esc(sourceTable.name + '.' + rel.column) + '</button><span class="inspector-relation-direction">يشير إلى</span>' +
          '<span class="inspector-relation-node" dir="ltr">' +
          esc(table.name + '.' + rel.referenced_column) + '</span></div>'
        );
      }
    }));

    const section = (title, count, content, emptyText) =>
      '<section class="inspector-section"><div class="inspector-section-heading"><h4>' + title +
      '</h4><span>' + count + '</span></div>' +
      (content || '<p class="inspector-empty">' + emptyText + '</p>') + '</section>';

    $('schema-inspector-content').innerHTML =
      section('الأعمدة والقيود', (table.columns || []).length + ' عمود',
        '<div class="inspector-column-list">' + (columns || '<div class="empty-state">لا توجد أعمدة.</div>') + '</div>',
        'لا توجد أعمدة.') +
      section('العلاقات الصادرة', outgoing.length + ' علاقة', outgoing,
        'هذا الجدول لا يشير إلى جداول أخرى بمفاتيح خارجية.') +
      section('العلاقات الواردة', incoming.length + ' علاقة', incoming.join(''),
        'لا توجد جداول أخرى تشير إلى هذا الجدول.');

    $('schema-table-inspector').hidden = false;
    window.requestAnimationFrame(() => $('schema-table-inspector').scrollIntoView({behavior:'smooth',block:'nearest'}));
  }
  $('close-schema-inspector').addEventListener('click', () => {
    $('schema-table-inspector').hidden = true;
    document.querySelectorAll('.schema-entity-card[aria-expanded]').forEach(card => card.setAttribute('aria-expanded', 'false'));
    selectedSchemaTable = null;
    const trigger = schemaInspectorTrigger;
    schemaInspectorTrigger = null;
    if (trigger?.isConnected) trigger.focus({preventScroll:true});
  });
  window.addEventListener('resize', () => window.requestAnimationFrame(drawSchemaLinks));

  async function loadMetadata() {
    try {
      const providers = await api('/api/v1/ai/providers');
      state.providers = providers.providers;
      renderModels(); updateSourceInputGate();
      $('connection-state').textContent = 'متصل';
      updateDashboard();
    } catch (error) {
      $('connection-state').textContent = 'تعذّر الاتصال';
      $('model').disabled = true;
      $('test-ai').disabled = true;
      updateSourceInputGate();
      setAIConnectionStatus('error', 'تعذر تحميل إعدادات مزودي الذكاء الاصطناعي. تحقق من اتصال التطبيق بالخادم.');
      updateDashboard();
      toast('تعذر تحميل إعدادات التطبيق من الخادم.');
    }
  }
  function renderModels() {
    const provider = $('provider').value;
    const config = state.providers[provider];
    const select = $('model');
    if (!config || !config.models) {
      select.innerHTML = '<option value="">النماذج غير متاحة</option>';
      select.disabled = true;
      updateAITestAvailability();
      updateSourceInputGate();
      return;
    }
    const previousModel = select.value;
    select.innerHTML = Object.entries(config.models).map(([value,label]) => `<option value="${esc(value)}">${esc(label)}</option>`).join('');
    select.value = Object.prototype.hasOwnProperty.call(config.models, previousModel) ? previousModel : config.default_model;
    select.disabled = false;
    updateAITestAvailability();
    updateSourceInputGate();
  }

  let aiValidationInProgress = false;
  function setAIConnectionStatus(status, message) {
    const statusElement = $('ai-connection-status');
    statusElement.dataset.state = status;
    $('ai-connection-message').textContent = message;
    const symbol = statusElement.querySelector('.ai-status-symbol');
    const icons = {success:'check',error:'alert',testing:'loader',ready:'info',empty:'info'};
    symbol.innerHTML = iconSvg(icons[status] || 'info', 16);
  }
  function updateAITestAvailability() {
    const hasKey = Boolean($('api-key').value.trim());
    $('test-ai').disabled = !hasKey || aiValidationInProgress || $('model').disabled || !$('model').value;
  }
  function invalidateAIConnectionStatus() {
    const hasKey = Boolean($('api-key').value.trim());
    setAIConnectionStatus(hasKey ? 'ready' : 'empty',
      hasKey ? 'المفتاح مُدخل. اختبر الاتصال للتحقق من صلاحيته.' : 'أدخل مفتاح API ثم اختبر الاتصال.');
    updateAITestAvailability();
  }
  function friendlyAIError(error) {
    const status = Number(error?.status);
    const message = String(error?.message || '').toLowerCase();
    if (status === 401 || /invalid api.?key|unauthori[sz]ed|authentication/.test(message)) return 'رفض المزود المفتاح. تحقق من صحته ومن اختيار المزود الصحيح.';
    if (status === 403 || /permission|forbidden|access denied/.test(message)) return 'المفتاح لا يملك صلاحية استخدام هذه الخدمة أو النموذج.';
    if (status === 404 || /model.*(not found|unsupported)|unknown model/.test(message)) return 'النموذج المحدد غير متاح لهذا المزود. اختر نموذجًا آخر.';
    if (status === 429 || /rate.?limit|quota|too many requests/.test(message)) return 'تم تجاوز حد الطلبات أو الحصة المتاحة. حاول لاحقًا أو تحقق من حساب المزود.';
    if (status >= 500 || /failed to fetch|network|timeout|timed out/.test(message)) return 'تعذر الوصول إلى خدمة المزود حاليًا. تحقق من الاتصال وحاول مجددًا.';
    return 'فشل اختبار الاتصال. تحقق من المفتاح والمزود والنموذج، ثم حاول مجددًا.';
  }
  function providerRequestError(error) {
    const raw = String(error?.message || 'حدث خطأ غير معروف.');
    const message = raw.toLowerCase();
    const status = Number(error?.status);
    if (status === 429 || /rate.?limit|tokens per minute|quota|too many requests/.test(message)) {
      const retry = raw.match(/try again in\s+([0-9.]+\s*(?:s|sec|seconds?))/i);
      const waitText = retry ? ` جرّب مرة أخرى بعد ${retry[1]}.` : ' انتظر حتى تتجدد الحصة ثم أعد المحاولة.';
      return 'تجاوز مزود الذكاء الاصطناعي حد الاستخدام المؤقت.' + waitText + ' لم تُنفذ العملية في الخلفية ولم نفقد المدخلات.';
    }
    if (status === 401 || /invalid api.?key|unauthori[sz]ed|authentication/.test(message)) return 'رفض المزود مفتاح API. تحقق من المفتاح ومن اختيار المزود.';
    if (status === 403 || /permission|forbidden|access denied/.test(message)) return 'المفتاح لا يملك صلاحية استخدام هذه الخدمة أو النموذج.';
    if (status === 404 || /model.*(not found|unsupported)|unknown model/.test(message)) return 'النموذج المحدد غير متاح لهذا المزود. اختر نموذجًا آخر.';
    if (status === 502) return `أعاد مزود الذكاء الاصطناعي خطأً بعد محاولة تلقائية محدودة. تفاصيل المزود: ${raw}`;
    if (status >= 500) return `حدث خطأ في خادم Tawleed أثناء مراجعة المصدر (HTTP ${status}). التفاصيل: ${raw}`;
    if (/failed to fetch|network|timeout|timed out/.test(message)) return `تعذر إكمال الاتصال بالخادم. التفاصيل: ${raw}`;
    return raw;
  }
  function isAISetupReady() {
    return Boolean($('provider').value && $('model').value && !$('model').disabled && $('api-key').value.trim());
  }
  function updateSourceInputGate() {
    const ready = isAISetupReady() && !aiValidationInProgress;
    const gate = $('source-inputs-gate');
    const note = $('source-inputs-locked-note');
    if (gate) gate.disabled = !ready;
    if (note) note.hidden = ready;
    if (note && !ready) {
      note.textContent = aiValidationInProgress
        ? 'انتظر انتهاء اختبار اتصال المزود قبل اختيار المصدر.'
        : !$('api-key').value.trim()
        ? 'أدخل مفتاح API في الخطوة الأولى لفتح خيارات المصدر.'
        : (!$('model').value || $('model').disabled)
          ? 'اختر مزودًا ونموذجًا متاحًا، وانتظر تحميل قائمة النماذج.'
          : 'أكمل إعداد المزود والنموذج ومفتاح API قبل اختيار المصدر.';
    }
  }
  function setAIValidationBusy(busy) {
    aiValidationInProgress = busy;
    $('provider').disabled = busy;
    $('model').disabled = busy || !Object.keys(state.providers[$('provider').value]?.models || {}).length;
    $('api-key').disabled = busy;
    $('api-key-toggle').disabled = busy;
    updateSourceInputGate();
    $('test-ai').setAttribute('aria-busy', String(busy));
    $('test-ai').innerHTML = busy ? iconSvg('loader', 15) + ' جارٍ اختبار الاتصال...' : iconSvg('check', 15) + ' اختبار اتصال المزود';
    updateAITestAvailability();
  }
  $('api-key-toggle').addEventListener('click', () => {
    const input = $('api-key');
    const reveal = input.type === 'password';
    input.type = reveal ? 'text' : 'password';
    $('api-key-toggle').setAttribute('aria-pressed', String(reveal));
    $('api-key-toggle').setAttribute('aria-label', reveal ? 'إخفاء مفتاح API' : 'إظهار مفتاح API');
    $('api-key-toggle').innerHTML = iconSvg(reveal ? 'eyeOff' : 'eye', 17);
    input.focus({preventScroll:true});
  });
  $('api-key').addEventListener('input', () => { invalidateAIConnectionStatus(); updateDashboard(); updateSourceInputGate(); });
  $('provider').addEventListener('change', () => { renderModels(); invalidateAIConnectionStatus(); updateSourceInputGate(); updateDashboard(); });
  $('model').addEventListener('change', () => { invalidateAIConnectionStatus(); updateSourceInputGate(); updateDashboard(); });
  $('provider').addEventListener('change', renderModels);
  $('ddl').addEventListener('input', updateDDLSize);
  function updateDDLSize() { $('ddl-size').textContent = `${$('ddl').value.length.toLocaleString('en-US')} حرف`; }
  async function loadSqlFile(file) {
    if (!file) return;
    const uploadBlock = $('sql-upload-block');
    uploadBlock.dataset.state = 'loading';
    $('file-name').textContent = 'جارٍ قراءة ' + file.name;
    try {
      $('ddl').value = await file.text();
      updateDDLSize();
      uploadBlock.dataset.state = 'loaded';
      $('file-name').textContent = file.name + ' — تم تحميله';
      toast('تم تحميل محتوى الملف إلى محرر SQL.', true);
    } catch (error) {
      uploadBlock.dataset.state = 'error';
      $('file-name').textContent = 'تعذرت قراءة الملف';
      toast(`تعذرت قراءة الملف: ${error.message}`);
    }
  }
  $('sql-file').addEventListener('change', event => loadSqlFile(event.target.files?.[0]));
  const sqlDropzone = $('sql-file-dropzone');
  ['dragenter','dragover'].forEach(eventName => sqlDropzone.addEventListener(eventName, event => {
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
    sqlDropzone.classList.add('is-dragover');
  }));
  sqlDropzone.addEventListener('dragleave', event => {
    if (!sqlDropzone.contains(event.relatedTarget)) sqlDropzone.classList.remove('is-dragover');
  });
  sqlDropzone.addEventListener('drop', event => {
    event.preventDefault();
    sqlDropzone.classList.remove('is-dragover');
    const droppedFiles = event.dataTransfer?.files;
    if (!droppedFiles?.length) return;
    if (droppedFiles.length > 1) { toast('اختر ملف SQL واحدًا في كل مرة.'); return; }
    const file = droppedFiles[0];
    if (!/\\.(sql|txt)$/i.test(file.name) && file.type !== 'text/plain') {
      toast('نوع الملف غير مدعوم. اختر ملف SQL أو TXT.');
      return;
    }
    try {
      const transfer = new DataTransfer();
      transfer.items.add(file);
      $('sql-file').files = transfer.files;
    } catch (_) {}
    loadSqlFile(file);
  });

  $('test-ai').addEventListener('click', async () => {
    if (aiValidationInProgress) return;
    const apiKey = $('api-key').value.trim();
    if (!apiKey) {
      setAIConnectionStatus('error', 'أدخل مفتاح API قبل اختبار الاتصال.');
      updateAITestAvailability();
      $('api-key').focus();
      return;
    }
    const provider = $('provider').value;
    const model = $('model').value;
    setAIValidationBusy(true);
    setAIConnectionStatus('testing', 'جارٍ اختبار المفتاح والاتصال بالنموذج...');
    try {
      const result = await api('/api/v1/ai/validate', {method:'POST',body:JSON.stringify({provider,model,api_key:apiKey})});
      const providerName = result.provider || (provider === 'gemini' ? 'Google Gemini' : 'Groq');
      setAIConnectionStatus('success', `الاتصال ناجح مع ${providerName}. يمكنك استخدام التحليل الذكي.`);
      toast(`تم اختبار الاتصال مع ${providerName} بنجاح.`, true);
    } catch (error) {
      const message = friendlyAIError(error);
      setAIConnectionStatus('error', message);
      toast(message);
    } finally { setAIValidationBusy(false); }
  });

  function clearReviewForNewSource({ddl, preserveOriginal, previousOriginalDdl}) {
    state.reviewId = null; state.inputFingerprint = null; state.approvalId = null;
    state.workflowMode = null; state.selectedSuggestionIds = [];
    state.supportBlockers = []; state.approved = false; state.compilation = null;
    state.analysis = null; state.metadata = null; state.schema = null; state.ddl = ddl;
    state.proposedDdl = ''; state.proposedSchema = null;
    state.generationRules = {};
    state.aiAnalysis = null; state.aiMetadata = null;
    state.generation = null; state.validation = null; state.validationDetails = []; state.issues = [];
    state.metrics = null; state.overallStatus = null; state.improvementDraft = null;
    state.originalDdl = preserveOriginal ? previousOriginalDdl : ddl;
    state.businessRulesAvailable = false; state.businessRulesEnabled = true;

    $('sql-diagnostic-result').hidden = true;
    $('schema-consistency-result').hidden = true;
    $('source-alignment-result').hidden = true;
    state.schemaConsistencyIssues = [];
    state.sourceAlignment = null;
    $('analysis-summary').hidden = true; $('analysis-summary').innerHTML = '';
    $('review-workflow-panel').hidden = true;
    $('improvement-draft-panel').hidden = true;
    $('review-ddl').value = ''; $('original-sql-details').hidden = true;
    $('original-sql-preview').value = '';
    $('schema-tables').innerHTML = '<div class="empty-state">جارٍ تحليل المصدر الجديد...</div>';
    $('schema-relations').innerHTML = '<div class="empty-state">ستظهر العلاقات بعد اكتمال التحليل.</div>';
    $('schema-business-rules').innerHTML = '<div class="empty-state">ستظهر قواعد العمل بعد اكتمال التحليل.</div>';
    $('schema-assumptions').innerHTML = '<div class="empty-state">ستظهر الافتراضات بعد اكتمال التحليل.</div>';
    $('table-count').textContent = '—';
    $('approve-workspace').disabled = true;
    $('approval-note').textContent = 'بانتظار اكتمال المراجعة الجديدة.';
  }

  async function prepareWorkspace() {
    const description = state.sourceMode === 'sql' ? '' : $('description').value.trim();
    const ddl = state.sourceMode === 'ai' ? '' : $('ddl').value.trim();
    const apiKey = $('api-key').value.trim();
    if (!apiKey) { toast('أدخل مفتاح API أولًا؛ جميع المسارات تحتاج مراجعة الذكاء الاصطناعي.'); $('api-key').focus(); return; }
    if (!$('provider').value) { toast('اختر مزود الذكاء الاصطناعي أولًا.'); $('provider').focus(); return; }
    if (!$('model').value || $('model').disabled) { toast('لم يتم تحميل نموذج صالح للمزود المحدد. تحقق من اتصال التطبيق بالخادم.'); $('model').focus(); return; }
    if (state.sourceMode === 'combined' && (!description || !ddl)) {
      toast('في وضع «الوصف + SQL» أدخل الوصف ومخطط SQL معًا. اختر وضعًا آخر إذا كنت ستستخدم أحدهما فقط.');
      (description ? $('ddl') : $('description')).focus(); return;
    }
    if (state.sourceMode === 'ai' && !description) { toast('أدخل وصف النظام ومتطلباته أولًا.'); $('description').focus(); return; }
    if (state.sourceMode === 'sql' && !ddl) { toast('أدخل مخطط SQL أولًا.'); $('ddl').focus(); return; }

    // Keep the currently reviewed session and its approval context untouched
    // until the new AI/local review has returned a usable result. A transient
    // provider error must never erase the user's reviewed SQL or session ID.
    const preserveOriginal = state.preserveOriginalOnNextPrepare;
    const previousOriginalDdl = state.originalDdl;
    const hadPreviousReview = Boolean(state.reviewId && state.inputFingerprint);
    const button = $('prepare-workspace');
    button.disabled = true; button.setAttribute('aria-busy','true'); button.textContent = 'جارٍ التحليل والفحص...';
    try {
      const prepared = await api('/api/v1/workspace/prepare', {method:'POST',body:JSON.stringify({
        description, ddl,
        provider:$('provider').value, model:$('model').value, api_key:apiKey
      })});

      // Only a completed response (including an explicit SQL/schema diagnostic)
      // supersedes the old review. A thrown HTTP/network/rate-limit error leaves
      // the old review available for recovery and the input field ready to retry.
      clearReviewForNewSource({ddl, preserveOriginal, previousOriginalDdl});

      if (prepared.status === 'schema_mismatch') {
        state.preserveOriginalOnNextPrepare = preserveOriginal;
        state.schemaConsistencyIssues = prepared.schema_consistency_issues || [];
        renderSchemaConsistencyMismatch(prepared);
        toast('لم يتطابق تحليل الذكاء الاصطناعي مع بنية SQL بعد إعادة المراجعة. لم يُسمح بالاعتماد.');
        return;
      }
      if (prepared.status === 'source_mismatch' || prepared.status === 'source_alignment_unresolved') {
        state.preserveOriginalOnNextPrepare = preserveOriginal;
        state.sourceAlignment = prepared.source_alignment || prepared.analysis?.source_alignment || null;
        renderSourceAlignmentBlocker(prepared);
        toast(prepared.status === 'source_mismatch'
          ? 'تم إيقاف المراجعة لأن الوصف وSQL يبدوان متعلقين بنظامين مختلفين.'
          : 'لم يتم حسم توافق الوصف وSQL بدرجة ثقة كافية؛ لم تُنشأ جلسة اعتماد.');
        return;
      }
      $('schema-consistency-result').hidden = true;
      $('source-alignment-result').hidden = true;
      if (prepared.status === 'sql_invalid') {
        state.preserveOriginalOnNextPrepare = preserveOriginal;
        renderSqlDiagnostic(prepared.diagnostic || {});
        toast('تعذّر تحليل SQL محليًا. راجع تشخيص الذكاء الاصطناعي قبل قبول أي تصحيح.');
        return;
      }

      state.preserveOriginalOnNextPrepare = false;
      state.mode = prepared.mode; state.analysis = prepared.analysis; state.metadata = prepared.metadata;
      state.sourceAlignment = prepared.source_alignment || prepared.analysis?.source_alignment || null;
      state.schema = prepared.schema; state.ddl = prepared.ddl || ddl;
      state.proposedDdl = prepared.preview_ddl || prepared.ddl || ddl;
      state.proposedSchema = prepared.preview_schema || prepared.schema || null;
      state.reviewId = prepared.review_id; state.inputFingerprint = prepared.input_fingerprint;
      state.approvalId = null;
      state.workflowMode = null; state.selectedSuggestionIds = [];
      state.supportBlockers = prepared.support_blockers || [];
      state.aiAnalysis = null; state.aiMetadata = null; state.compilation = null; state.approved = false;
      state.generationRules = {};
      state.improvementDraft = null; $('improvement-draft-panel').hidden = true;
      state.generation = null; state.validation = null; state.validationDetails = []; state.issues = [];
      state.metrics = null; state.overallStatus = null;
      renderReview(prepared); setReviewTab('overview'); updateDashboard(); setPage('review');
      toast('اكتملت مراجعة الذكاء الاصطناعي. راجع المخطط واختر اعتماد النسخة الحالية أو إنشاء مسودة تحسين.', true);
    } catch (error) {
      const recoveryNote = hadPreviousReview
        ? 'احتفظنا بجلسة المراجعة السابقة؛ يمكنك إعادة المحاولة دون فقدها.'
        : 'لم تُنشأ جلسة مراجعة جديدة؛ يمكنك إعادة المحاولة بالمدخلات نفسها.';
      const friendly = providerRequestError(error);
      toast(`تعذّرت مراجعة المصدر: ${friendly} ${recoveryNote}`);
    } finally {
      button.disabled = false; button.removeAttribute('aria-busy');
      button.innerHTML = 'مراجعة المصدر بالذكاء الاصطناعي <span aria-hidden="true">←</span>';
    }
  }
  $('prepare-workspace').addEventListener('click', prepareWorkspace);

  function renderSqlDiagnostic(diagnostic) {
    const panel = $('sql-diagnostic-result');
    panel.hidden = false;
    $('sql-diagnostic-summary').textContent = diagnostic.summary_ar || 'لم يتمكن المحلل المحلي من قراءة SQL. راجع التفاصيل أدناه.';
    const issues = diagnostic.issues || [];
    $('sql-diagnostic-issues').innerHTML = issues.length
      ? issues.map(item => `<div class="detail-card"><b>${esc(item.severity === 'error' ? 'خطأ' : 'تحذير')}${item.location ? ` · ${esc(item.location)}` : ''}</b><p>${esc(item.message_ar)}</p><small>${esc(item.suggested_fix_ar)}</small></div>`).join('')
      : '<div class="empty-state">لم يحدد النموذج مشكلة بعينها. راجع رسالة المحلل المحلي وتحقق من SQL.</div>';
    const hasCorrection = Boolean(diagnostic.is_repairable && diagnostic.corrected_sql);
    $('sql-correction-wrap').hidden = !hasCorrection;
    $('sql-corrected-draft').value = hasCorrection ? diagnostic.corrected_sql : '';
    if (diagnostic.local_parser_error) {
      $('sql-diagnostic-issues').insertAdjacentHTML('afterbegin', `<div class="callout callout-warning"><b>نتيجة المحلل المحلي</b><p>${esc(diagnostic.local_parser_error)}</p></div>`);
    }
    if ((diagnostic.warnings || []).length) {
      $('sql-diagnostic-issues').insertAdjacentHTML('beforeend', diagnostic.warnings.map(w => `<div class="callout"><p>${esc(w)}</p></div>`).join(''));
    }
  }

  function renderSchemaConsistencyMismatch(result) {
    const panel = $('schema-consistency-result');
    const issues = result.schema_consistency_issues || [];
    $('schema-consistency-summary').textContent = `لم ينجح التحقق البنيوي بعد ${result.review_attempts || 2} محاولتين للمراجعة. لا توجد جلسة اعتماد صالحة لهذه النتيجة.`;
    $('schema-consistency-issues').innerHTML = issues.length
      ? issues.map(item => `<div class="detail-card"><b>اختلاف بنيوي</b><p>${esc(item)}</p></div>`).join('')
      : '<div class="empty-state">لم تُحدد تفاصيل للاختلاف.</div>';
    panel.hidden = false;
    panel.scrollIntoView({behavior:'smooth',block:'nearest'});
  }

  function renderSourceAlignmentBlocker(result) {
    const panel = $('source-alignment-result');
    const assessment = result.source_alignment || result.analysis?.source_alignment || {};
    const isFundamental = result.status === 'source_mismatch';
    $('source-alignment-title').textContent = isFundamental
      ? 'الوصف وSQL يبدوان متعلقين بنظامين مختلفين'
      : 'لم يُحسم توافق الوصف مع SQL';
    $('source-alignment-summary').textContent = assessment.summary_ar ||
      (isFundamental ? 'كشف الفحص تعارضًا جوهريًا بين غرض الوصف وبنية SQL.' : 'لم تتوفر أدلة كافية لتأكيد التوافق بين المصدرين.');
    const groups = [
      ['النطاق المذكور في الوصف', assessment.description_scope || []],
      ['النطاق الذي تدعمه بنية SQL', assessment.sql_scope || []],
      ['أوجه الاختلاف', assessment.differences || []]
    ];
    $('source-alignment-details').innerHTML = groups
      .filter(([, items]) => items.length)
      .map(([title, items]) => `<div class="detail-card"><b>${esc(title)}</b><ul>${items.map(item => `<li>${esc(item)}</li>`).join('')}</ul></div>`)
      .join('') || '<div class="empty-state">لم تتوفر تفاصيل كافية للمقارنة.</div>';
    $('source-alignment-note').textContent = isFundamental
      ? 'لم تُنشأ جلسة مراجعة أو اعتماد. تأكد من إدخال SQL الخاص بالنظام المقصود، أو صحّح الوصف ليعكس الغرض نفسه، ثم أعد المراجعة.'
      : 'لم تُنشأ جلسة مراجعة أو اعتماد لأن التوافق غير محسوم. أضف تفاصيل توضح غرض النظام أو أسماء الجداول والأعمدة ثم أعد المراجعة.';
    panel.hidden = false;
    panel.scrollIntoView({behavior:'smooth',block:'nearest'});
  }

  function renderSourceAlignmentNotice(assessment) {
    if (!assessment || assessment.status === 'not_applicable') return;
    const summary = assessment.summary_ar || '';
    if (assessment.status === 'partial_mismatch') {
      const differences = assessment.differences || [];
      $('analysis-summary').insertAdjacentHTML('beforeend',
        `<div class="callout callout-warning" style="margin-top:12px"><b>اختلاف جزئي بين الوصف وSQL</b><p>${esc(summary)}</p>${differences.length ? `<ul>${differences.map(item => `<li>${esc(item)}</li>`).join('')}</ul>` : ''}<p>المراجعة مستمرة، لكن المتطلبات غير الموجودة في SQL لا تُعد مطبقة. راجع الاقتراحات، واختيار استخدام SQL كما هو يعني قبول بنيته الحالية دون هذه التغييرات.</p></div>`
      );
    } else if (assessment.status === 'aligned' && assessment.confidence === 'high') {
      $('analysis-summary').insertAdjacentHTML('beforeend',
        `<div class="callout" style="margin-top:12px"><b>لم يظهر تعارض جوهري بين المصدرين</b><p>${esc(summary)}</p><p>هذا فحص توافق دلالي أولي، ولا يحل محل التحقق البنيوي المحلي ومراجعتك للتصميم.</p></div>`
      );
    }
  }

  $('accept-sql-correction').addEventListener('click', async () => {
    const corrected = $('sql-corrected-draft').value.trim();
    if (!corrected) { toast('لا توجد مسودة SQL مصححة لقبولها.'); return; }
    $('ddl').value = corrected;
    if (state.sourceMode === 'ai') setSourceMode('combined');
    state.preserveOriginalOnNextPrepare = true;
    updateDDLSize();
    $('sql-diagnostic-result').hidden = true;
    await prepareWorkspace();
  });

  function renderReview(prepared = {}) {
    setReviewTab('overview');
    $('review-source-status').textContent = state.mode === 'ai' ? 'وصف راجعه AI' : state.mode === 'combined' ? 'وصف + SQL · مراجعة AI' : 'SQL · مراجعة AI';
    const proposedDdl = state.proposedDdl || state.ddl || prepared.preview_ddl || prepared.schema?.source_sql || '';
    const finalSchema = prepared.preview_schema || state.proposedSchema || prepared.schema || state.schema;
    $('review-ddl').value = proposedDdl;
    $('review-ddl').readOnly = false;
    $('original-sql-details').hidden = !state.originalDdl;
    $('original-sql-preview').value = state.originalDdl || '';
    $('analysis-summary').hidden = !state.analysis;
    $('review-workflow-panel').hidden = !state.analysis;
    $('improvement-draft-panel').hidden = true;
    if (state.analysis) {
      const a = state.analysis;
      $('analysis-summary').innerHTML = `<div class="analysis-header"><div class="analysis-symbol">✦</div><div><h3>${esc(a.system_name)}</h3><p>${esc(a.summary_ar)}</p><div class="analysis-meta"><span class="tag">${a.tables.length} جدول</span><span class="tag">${a.relationships.length} علاقة</span><span class="tag">${a.business_rules.length} قاعدة عمل</span><span class="tag">${a.edge_cases.length} حالة مقترحة</span><span class="tag">${(a.improvement_suggestions || []).length} تحسين اختياري</span></div></div></div>`;
      $('analysis-summary').insertAdjacentHTML('beforeend', '<div class="callout" style="margin-top:12px">دور الذكاء الاصطناعي هنا هو فهم التصميم ومراجعته واقتراح التحسينات. لن يُنشئ السجلات؛ التوليد والتحقق ينفذهما المحرك المحلي بعد اعتمادك.</div>');
      renderSourceAlignmentNotice(state.sourceAlignment || a.source_alignment);
      if (state.mode !== 'ai' && prepared.schema) {
        $('analysis-summary').innerHTML += `<div class="callout" style="margin-top:12px;background:#eaf7f0;color:#26765a">اجتاز تمثيل الذكاء الاصطناعي التحقق البنيوي: الجداول والأعمدة والمفاتيح الأساسية والأجنبية تطابق ما استخرجه محلل SQL المحلي.</div>`;
      }
      // Preserve the existing Arabic AI table labels for description-only
      // reviews. The SQL / JSON tab separately shows the locally parsed final
      // schema preview, which is the structural source of truth.
      if (state.mode !== 'ai' && prepared.schema) {
        renderTablesFromSchema(prepared.schema); renderRelationsFromSchema(prepared.schema);
      } else { renderTablesFromAnalysis(a); renderRelations(a); }
      renderImprovementSuggestions(a.improvement_suggestions || []);
    } else {
      if (finalSchema) {
        renderTablesFromSchema(finalSchema); renderRelationsFromSchema(finalSchema);
      }
    }
    if (state.supportBlockers.length) {
      $('analysis-summary').insertAdjacentHTML('beforeend', `<div class="callout callout-warning support-blockers"><b>ميزات غير مدعومة في محرك التوليد</b><ul>${state.supportBlockers.map(item => `<li>${esc(item)}</li>`).join('')}</ul><span>يمكنك مراجعة التصميم، لكن لن يُسمح باعتماده للتوليد حتى إزالة هذه الميزة من SQL.</span></div>`);
    }
    updateReviewControls();
  }

  function renderImprovementSuggestions(suggestions) {
    const container = $('improvement-suggestions');
    const actionable = suggestions.filter(item => item.requires_schema_change === true);
    const informational = suggestions.filter(item => item.requires_schema_change !== true);
    $('improvement-selection-hint').hidden = actionable.length === 0;
    if (!suggestions.length) {
      container.innerHTML = '<div class="empty-state">لم يقترح الذكاء الاصطناعي تحسينات اختيارية في هذه المراجعة. يمكنك استخدام التصميم كما هو.</div>';
      $('choose-improvements').disabled = true;
      return;
    }
    $('choose-improvements').disabled = actionable.length === 0;
    const actionCards = actionable.map(item => `
      <label class="improvement-suggestion-card">
        <input type="checkbox" class="improvement-suggestion-check" value="${esc(item.suggestion_id)}" aria-label="قبول الاقتراح: ${esc(item.title_ar)}">
        <span><b>${esc(item.title_ar)}</b><small>${esc(item.issue_ar)}</small><small><strong>الفائدة:</strong> ${esc(item.benefit_ar)}</small><small><strong>التوصية:</strong> ${esc(item.recommendation_ar)}</small><em>${esc(item.priority)} · ${esc(item.category)} · يتطلب تعديل SQL</em></span>
      </label>`).join('');
    const infoCards = informational.map(item => `
      <div class="improvement-suggestion-card improvement-suggestion-note">
        <span><b>${esc(item.title_ar)}</b><small>${esc(item.issue_ar)}</small><small><strong>الفائدة:</strong> ${esc(item.benefit_ar)}</small><small><strong>التوصية:</strong> ${esc(item.recommendation_ar)}</small><em>${esc(item.priority)} · ${esc(item.category)} · لا يتطلب تعديل SQL</em></span>
      </div>`).join('');
    container.innerHTML = (actionCards || '<div class="empty-state">لا توجد اقتراحات بنيوية قابلة للتطبيق على SQL في هذه المراجعة.</div>') + infoCards;
  }

  async function chooseWorkflowMode(mode, selectedSuggestionIds = []) {
    if (!state.reviewId || !state.inputFingerprint) { toast('لا توجد جلسة مراجعة صالحة. أعد التحليل.'); return; }
    const response = await api('/api/v1/workspace/select-mode', {method:'POST',body:JSON.stringify({
      review_id:state.reviewId, input_fingerprint:state.inputFingerprint,
      mode, selected_suggestion_ids:selectedSuggestionIds
    })});
    state.workflowMode = response.workflow_mode; state.inputFingerprint = response.input_fingerprint;
    state.selectedSuggestionIds = response.selected_suggestion_ids || [];
    updateReviewControls();
    return response;
  }

  $('choose-as-is').addEventListener('click', async () => {
    try {
      await chooseWorkflowMode('as_is', []);
      document.querySelectorAll('.improvement-suggestion-check').forEach(input => { input.checked = false; });
      state.improvementDraft = null;
      $('improvement-draft-panel').hidden = true;
      toast('تم اختيار النسخة الحالية دون تطبيق أي تحسين اختياري.', true);
    } catch (error) { toast(`تعذر حفظ اختيارك: ${error.message}`); }
  });

  $('choose-improvements').addEventListener('click', async () => {
    const selected = [...document.querySelectorAll('.improvement-suggestion-check:checked')].map(input => input.value);
    if (!selected.length) { toast('اختر اقتراح تحسين واحداً على الأقل.'); return; }
    try {
      await chooseWorkflowMode('improve', selected);
      await requestImprovedDraft();
    } catch (error) { toast(`تعذر تطبيق التحسينات: ${providerRequestError(error)}`); }
  });

  async function requestImprovedDraft() {
    const button = $('choose-improvements'); button.disabled = true; button.textContent = 'جارٍ إعداد مسودة مستقلة...';
    try {
      const result = await api('/api/v1/workspace/improve', {method:'POST',body:JSON.stringify({
        review_id:state.reviewId, input_fingerprint:state.inputFingerprint, api_key:$('api-key').value.trim()
      })});
      state.improvementDraft = result;
      if (!state.originalDdl && result.original_sql) state.originalDdl = result.original_sql;
      $('original-sql-details').hidden = !state.originalDdl;
      $('original-sql-preview').value = state.originalDdl || result.original_sql || '';
      $('improvement-draft-summary').textContent = result.summary_ar;
      $('improved-sql-preview').value = result.improved_sql;
      $('improvement-draft-warnings').innerHTML = [
        ...(result.applied_suggestions || []).map(item => `<div class="callout"><b>تغيير مطبق</b><p>${esc(item)}</p></div>`),
        ...(result.warnings || []).map(item => `<div class="callout callout-warning"><b>تنبيه</b><p>${esc(item)}</p></div>`),
        ...(result.support_blockers || []).map(item => `<div class="callout callout-warning"><b>ميزة غير مدعومة</b><p>${esc(item)}</p></div>`)
      ].join('');
      $('improvement-draft-panel').hidden = false;
      $('improvement-draft-panel').scrollIntoView({behavior:'smooth',block:'start'});
      toast('أُنشئت مسودة SQL مستقلة. راجعها، ثم استخدمها لإجراء مراجعة جديدة قبل الاعتماد.', true);
    } catch (error) { toast(`تعذر إنشاء النسخة المحسّنة: ${providerRequestError(error)}`); }
    finally { button.disabled = false; button.textContent = 'إنشاء مسودة بالتغييرات المختارة'; }
  }

  $('accept-improved-sql').addEventListener('click', async () => {
    const improved = $('improved-sql-preview').value.trim();
    if (!improved) { toast('مسودة SQL المحسّنة فارغة.'); return; }
    $('ddl').value = improved;
    if (state.mode === 'ai') setSourceMode('combined');
    state.preserveOriginalOnNextPrepare = true;
    updateDDLSize();
    await prepareWorkspace();
  });

  $('restore-original-sql').addEventListener('click', async () => {
    const original = (state.originalDdl || state.improvementDraft?.original_sql || $('original-sql-preview').value || '').trim();
    if (!original) { toast('لا توجد نسخة SQL أصلية محفوظة لاستعادتها.'); return; }
    $('ddl').value = original;
    if (state.mode === 'ai') setSourceMode('combined');
    state.preserveOriginalOnNextPrepare = true;
    updateDDLSize();
    await prepareWorkspace();
  });

  function updateReviewControls() {
    const selected = state.workflowMode;
    const hasStructuralSuggestions = (state.analysis?.improvement_suggestions || []).some(item => item.requires_schema_change === true);
    $('choose-as-is').classList.toggle('selected', selected === 'as_is');
    $('choose-improvements').classList.toggle('selected', selected === 'improve');
    $('approval-note').textContent = selected === 'as_is'
      ? 'تم اختيار النسخة الحالية دون تغييرات اختيارية. يمكنك اعتمادها بعد مراجعة المخطط.'
      : selected === 'improve'
        ? 'راجع مسودة SQL المحسّنة، أو أعد محاولة إنشاء المسودة.'
        : 'اختر اعتماد النسخة الحالية أو حدد اقتراحات بنيوية لإنشاء مسودة مستقلة.';
    $('choose-as-is').disabled = false;
    $('choose-improvements').disabled = !hasStructuralSuggestions;
    $('approve-workspace').disabled = selected !== 'as_is' || state.supportBlockers.length > 0;
    if (selected === 'improve') {
      $('approval-note').textContent = state.improvementDraft
        ? 'راجع مسودة SQL المحسّنة واقبلها لإعادة مراجعتها. لا يمكن اعتماد جلسة التحسين قبل مراجعة النسخة الجديدة.'
        : 'تعذّر إعداد مسودة التحسين أو لم تكتمل بعد. أعد محاولة تطبيق الاقتراحات؛ لا يمكن اعتماد هذه الجلسة مباشرة.';
    }
    if (state.supportBlockers.length) $('approval-note').textContent = 'توجد ميزات لا يدعمها المحرك؛ يجب تعديل SQL وإعادة مراجعته قبل التوليد.';
  }

  function renderTablesFromAnalysis(a) {
    $('table-count').textContent = `${a.tables.length} جدول`;
    $('schema-tables').innerHTML = a.tables.map(table => `<div class="schema-table-card"><div class="schema-table-head"><b>${esc(table.display_name_ar)} <small dir="ltr">${esc(table.name)}</small></b><small>${table.columns.length} عمود</small></div>${table.columns.map(col=>`<div class="column-line"><code>${esc(col.name)}</code><span>${esc(col.display_name_ar)} · ${esc(col.sql_type)}${col.primary_key?' · PK':''}${col.unique?' · UNIQUE':''}${col.nullable?'':' · NOT NULL'}</span></div>`).join('')}</div>`).join('');
  }
  function renderTablesFromSchema(schema) {
    if (!schema?.tables) { $('schema-tables').innerHTML='<div class="empty-state">لا يوجد مخطط بعد.</div>'; $('table-count').textContent='0 جدول'; return; }
    const tables = Object.values(schema.tables); $('table-count').textContent = `${tables.length} جدول`;
    $('schema-tables').innerHTML = tables.map(table=>`<div class="schema-table-card"><div class="schema-table-head"><b dir="ltr">${esc(table.name)}</b><small>${table.columns.length} عمود</small></div>${table.columns.map(col=>`<div class="column-line"><code>${esc(col.name)}</code><span>${esc(col.sql_type)}${col.is_primary_key?' · PK':''}${col.unique?' · UNIQUE':''}${col.nullable?'':' · NOT NULL'}</span></div>`).join('')}</div>`).join('');
  }
  function renderRelations(a) {
    const relationCards = (a.relationships || []).map(rel =>
      `<div class="detail-card"><b>${esc(rel.source_table)}.${esc(rel.source_column)} ← ${esc(rel.target_table)}.${esc(rel.target_column)}</b><p>${esc(rel.description_ar || 'علاقة مستخرجة من تحليل المخطط')} · ${esc(rel.cardinality || 'Cardinality غير محدد')}</p></div>`
    );
    const ruleCards = (a.business_rules || []).map(rule =>
      `<div class="detail-card"><b>${esc(rule.rule_type)} · ${esc(rule.table)}.${esc(rule.column)}</b><p>${esc(rule.description_ar || 'قاعدة مستخرجة من التحليل')}</p><small>راجع حالة دعم هذه القاعدة قبل التوليد.</small></div>`
    );
    const assumptions = [
      ...(a.assumptions || []).map(item => ({title:'افتراض',detail:item})),
      ...(a.edge_cases || []).map(item => ({title:'حالة حدّية مقترحة',detail:typeof item === 'string' ? item : JSON.stringify(item)})),
    ];
    $('schema-relations').innerHTML = relationCards.length ? relationCards.join('') : '<div class="empty-state">لا توجد علاقات إضافية مستخرجة من التحليل.</div>';
    $('schema-business-rules').innerHTML = ruleCards.length ? ruleCards.join('') : '<div class="empty-state">لا توجد قواعد عمل مستخرجة من التحليل.</div>';
    $('schema-assumptions').innerHTML = assumptions.length ? assumptions.map(item => `<div class="detail-card"><b>${esc(item.title)}</b><p>${esc(item.detail)}</p></div>`).join('') : '<div class="empty-state">لا توجد افتراضات أو حالات إضافية مسجلة.</div>';
  }
  function renderRelationsFromSchema(schema) {
    const relationCards = [];
    Object.values(schema?.tables || {}).forEach(table => (table.foreign_keys || []).forEach(rel =>
      relationCards.push(`<div class="detail-card"><b>${esc(table.name)}.${esc(rel.column)} ← ${esc(rel.referenced_table)}.${esc(rel.referenced_column)}</b><p>مفتاح خارجي</p></div>`)
    ));
    const rules = Object.entries(state.generationRules || {}).map(([key,value]) =>
      `<div class="detail-card"><b>${esc(key)}</b><p dir="ltr">${esc(JSON.stringify(value))}</p><small>قاعدة عمل مستخرجة من المراجعة.</small></div>`
    );
    $('schema-relations').innerHTML = relationCards.length ? relationCards.join('') : '<div class="empty-state">لا توجد مفاتيح خارجية معرّفة في المخطط.</div>';
    $('schema-business-rules').innerHTML = rules.length ? rules.join('') : '<div class="empty-state">لا توجد قواعد عمل إضافية في المصدر الحالي.</div>';
    $('schema-assumptions').innerHTML = '<div class="empty-state">لا توجد افتراضات إضافية مسجلة في مسار SQL.</div>';
  }
  $('approve-workspace').addEventListener('click', async () => {
    if (!state.reviewId || !state.inputFingerprint) {
      toast('لا توجد جلسة مراجعة صالحة. أعد تحليل المصدر أولاً.');
      return;
    }
    if (state.workflowMode !== 'as_is' && state.workflowMode !== 'improve') {
      toast('اختر أولاً استخدام التصميم كما هو أو تطبيق تحسينات الذكاء الاصطناعي.');
      return;
    }
    if (state.supportBlockers.length) {
      toast('لا يمكن اعتماد المخطط: يحتوي على ميزات لا يدعمها المحرك حالياً.');
      return;
    }
    const reviewedDdl = (state.proposedDdl || state.ddl || '').trim();
    const editedDdl = $('review-ddl').value.trim();
    if (editedDdl !== reviewedDdl) {
      $('ddl').value = editedDdl;
      if (state.mode === 'ai') setSourceMode('combined');
      state.preserveOriginalOnNextPrepare = true;
      updateDDLSize();
      setPage('source');
      toast('تم تعديل SQL بعد المراجعة. أعد تحليل النسخة المعدلة قبل اعتمادها.');
      return;
    }
    const button = $('approve-workspace');
    button.disabled = true; button.setAttribute('aria-busy','true'); button.textContent = 'جارٍ اعتماد المخطط...';
    try {
      const approved = await api('/api/v1/workspace/approve', {method:'POST',body:JSON.stringify({
        review_id:state.reviewId, input_fingerprint:state.inputFingerprint, confirmed:true
      })});
      state.analysis = approved.analysis || state.analysis;
      state.schema = approved.schema; state.ddl = approved.ddl;
      state.proposedDdl = approved.ddl; state.proposedSchema = approved.schema;
      state.generationRules = approved.generation_rules || {};
      state.compilation = approved.compilation; state.approved = true;
      state.reviewId = approved.review_id; state.inputFingerprint = approved.input_fingerprint;
      state.approvalId = approved.approval_id;
      state.aiAnalysis = approved.analysis || null; state.aiMetadata = state.metadata;
      state.businessRulesAvailable = Object.keys(state.generationRules).length > 0;
      renderTablesFromSchema(state.schema);
      if (state.analysis) renderRelations(state.analysis); else renderRelationsFromSchema(state.schema);
      updateDashboard(); setPage('generation'); toast('تم اعتماد نسخة المراجعة المحفوظة على الخادم. محرك التوليد جاهز.', true);
    } catch (error) { toast(`لم يتم اعتماد المخطط: ${error.message}`); }
    finally { button.disabled = false; button.removeAttribute('aria-busy'); button.innerHTML='اعتماد المخطط والمتابعة <span aria-hidden="true">←</span>'; }
  });

  $('records-count').addEventListener('input', () => $('records-value').textContent = $('records-count').value);
  $('use-seed').addEventListener('change', () => $('seed-value').disabled = !$('use-seed').checked);
  function renderGenerationSetup() {
    const tables = Object.values(state.schema?.tables || {});
    const counts = [
      ['الجداول',tables.length,'المخطط المعتمد'],
      ['الأعمدة',tables.reduce((n,t)=>n+t.columns.length,0),'في جميع الجداول'],
      ['العلاقات',tables.reduce((n,t)=>n+t.foreign_keys.length,0),'مفاتيح خارجية'],
      ['قواعد العمل',Object.values(state.generationRules || {}).reduce((n,v)=>n+(Array.isArray(v)?v.length:0),0),'قواعد قابلة للتطبيق']
    ];
    $('generation-schema-summary').innerHTML = counts.map(([name,value,note])=>`<div class="metric-card"><small>${name}</small><strong>${value}</strong><em>${note}</em></div>`).join('');
    const unsupported = state.compilation?.unsupported_rules || [];
    $('rule-notes').textContent = unsupported.length ? `قواعد لم تُطبق آلياً: ${unsupported.join('، ')}` : '';
  }
  $('run-generation').addEventListener('click', async () => {
    const button = $('run-generation'); button.disabled = true; button.setAttribute('aria-busy','true'); button.textContent='جارٍ التوليد والتحقق...';
    try {
      if (!state.reviewId || !state.approvalId || !state.inputFingerprint) {
        throw new Error('لا يوجد اعتماد صالح لهذه الجلسة. ارجع إلى مراجعة المخطط واعتمده من جديد.');
      }
      const output = await api('/api/v1/generate', {method:'POST',body:JSON.stringify({
        ddl:state.ddl, review_id:state.reviewId, approval_id:state.approvalId,
        input_fingerprint:state.inputFingerprint,
        records_per_table:Number($('records-count').value), edge_case_mode:$('edge-mode').checked,
        seed:Number($('seed-value').value || 42), use_seed:$('use-seed').checked,
        use_business_rules:$('use-rules').checked
      })});
      state.generation = output.generation_result; state.validation = output.validation;
      state.issues = output.business_rule_issues || []; state.overallStatus = output.overall_status;
      state.metrics = output.metrics; state.businessRulesAvailable = output.business_rules_available;
      state.businessRulesEnabled = output.business_rules_enabled; updateDashboard(); setPage('results');
      toast('اكتمل التوليد وفحص البيانات بواسطة SQLite.', true);
    } catch (error) { toast(`فشل التوليد أو التحقق: ${error.message}`); }
    finally { button.disabled = false; button.removeAttribute('aria-busy'); button.innerHTML='توليد البيانات والتحقق <span aria-hidden="true">⚙</span>'; }
  });

  function renderValidationRows() {
    const details = state.validationDetails || [];
    const query = (state.validationSearch || '').trim().toLowerCase();
    const status = state.validationStatus || 'all';
    const filtered = details.filter(item => {
      const matchesStatus = status === 'all' || item.status === status;
      const text = [item.table,item.record_type,item.status,item.error_type,item.message].join(' ').toLowerCase();
      return matchesStatus && (!query || text.includes(query));
    });
    $('detail-count').textContent = filtered.length + ' من ' + details.length + ' فحص';
    $('validation-rows').innerHTML = filtered.slice(0,300).map(item => {
      const statusMeta = {
        SUCCESS: {label:'نجاح', className:'success'},
        EXPECTED_FAILURE: {label:'فشل متوقع', className:'expected'},
        UNEXPECTED_FAILURE: {label:'فشل غير متوقع', className:'failed'},
        UNEXPECTED_SUCCESS: {label:'نجاح غير متوقع', className:'unexpected-success'},
        UNVERIFIED_FAILURE: {label:'فشل غير مثبت', className:'unverified-failure'},
        NOT_VERIFIED: {label:'غير متحقق', className:'unverified-failure'}
      };
      const meta = statusMeta[item.status];
      const rowClass = meta?.className || 'failed';
      const label = meta?.label || item.status;
      const title = item.status === 'EXPECTED_FAILURE'
        ? 'فشل متوقع: رفض سجل اختبار غير صالح'
        : [item.status, item.message].filter(Boolean).join(' — ');
      return '<tr><td dir="ltr">'+esc(item.table)+'</td><td>'+esc(item.record_type)+'</td><td><span class="status-label '+rowClass+'" data-status="'+esc(item.status)+'" title="'+esc(title)+'">'+esc(label)+'</span></td><td>'+esc(item.error_type || '—')+'</td><td>'+esc(item.message || '—')+'</td></tr>';
    }).join('') || '<tr><td colspan="5">لا توجد نتائج مطابقة لعوامل التصفية.</td></tr>';
  }
  $('validation-search').addEventListener('input', event => { state.validationSearch=event.target.value; renderValidationRows(); });
  $('validation-status-filter').addEventListener('change', event => { state.validationStatus=event.target.value; renderValidationRows(); });

  function renderResults() {
    const statusMap = {SUCCESS:'تم التحقق بنجاح',PARTIALLY_VERIFIED:'تحقق جزئي',EXPECTED_FAILURE:'مخالفات متوقعة',UNEXPECTED_FAILURE:'إخفاق غير متوقع',UNEXPECTED_SUCCESS:'نجاح غير متوقع',UNVERIFIED_FAILURE:'فشل غير مثبت',NOT_VERIFIED:'لم يكتمل التحقق'};
    const status = state.overallStatus || 'UNKNOWN'; $('overall-status').textContent = statusMap[status] || status;
    $('overall-status').className = `review-status ${status==='SUCCESS'?'success':''}`;
    const metrics = state.metrics || {}; const items = [
      ['السجلات الصحيحة',metrics.valid_records || 0,'بيانات طبيعية'],['حالات الحواف الصالحة',metrics.valid_edge_records || 0,'قيم صالحة غير معتادة'],
      ['اختبارات المخالفات',metrics.invalid_tests || 0,'سجلات يجب رفضها'],['السجلات المفحوصة',metrics.tested_records || 0,'داخل SQLite'],
      ['الإخفاقات المتوقعة',metrics.expected_failures || 0,'رفض مطابق للقيد'],['إخفاقات غير متوقعة',metrics.unexpected_failures || 0,'تحتاج مراجعة'],
      ['رفض غير مثبت',metrics.unverified_failures || 0,'لم يثبت سببه بدقة'],['العلاقات',metrics.relationships || 0,'في المخطط']
    ];
    $('result-metrics').innerHTML = items.map(([label,value,note])=>`<div class="metric-card"><small>${label}</small><strong>${Number(value).toLocaleString('en-US')}</strong><em>${note}</em></div>`).join('');
    const v = state.validation || {};
    $('validation-summary').innerHTML = [
      ['إدراج ناجح',v.successfully_inserted,'good'],['فشل متوقع',v.expected_failures,'good'],['فشل غير متوقع',v.unexpected_failures,'bad'],
      ['NOT NULL',v.not_null_violations,''],['UNIQUE',v.unique_violations,''],['FOREIGN KEY',v.foreign_key_violations,''],['CHECK',v.check_violations,'']
    ].map(([name,value,cls])=>`<span class="summary-chip ${cls}">${name}: ${value || 0}</span>`).join('');
    state.validationDetails = v.details || [];
    $('validation-search').value = state.validationSearch || '';
    $('validation-status-filter').value = state.validationStatus || 'all';
    renderValidationRows();
    const issueItems = Array.isArray(state.issues) ? state.issues : [];
    $('business-rule-issues').innerHTML = issueItems.length
      ? '<div class="finding-list">' + issueItems.map((item,index) => '<div class="finding-item"><b>ملاحظة قاعدة عمل ' + (index+1) + '</b><small dir="auto">' + esc(typeof item === 'string' ? item : JSON.stringify(item)) + '</small></div>').join('') + '</div>'
      : '<div class="empty-state">لا توجد مخالفات إضافية لقواعد العمل في هذه الجلسة.</div>';
    const generated = state.generation || {}, notes=[];
    (generated.warnings || []).forEach(item => notes.push({title:'تحذير المحرك',detail:typeof item === 'string' ? item : JSON.stringify(item)}));
    (generated.blocked_tables || []).forEach(item => notes.push({title:'جدول متعذر',detail:typeof item === 'string' ? item : JSON.stringify(item)}));
    (generated.cycles || []).forEach(item => notes.push({title:'علاقة دورية',detail:typeof item === 'string' ? item : JSON.stringify(item)}));
    (state.compilation?.unsupported_rules || []).forEach(item => notes.push({title:'قاعدة عمل لم يطبقها المحرك آليًا',detail:typeof item === 'string' ? item : JSON.stringify(item)}));
    $('generation-notes').innerHTML = notes.length
      ? '<div class="finding-list">' + notes.map(item => '<div class="finding-item"><b>'+esc(item.title)+'</b><small dir="auto">'+esc(item.detail)+'</small></div>').join('') + '</div>'
      : '<div class="empty-state">لا توجد تحذيرات أو جداول متعذرة أو دورات مُسجلة.</div>';
    $('valid-data-preview').textContent = pretty({valid_records:state.generation.valid_records,valid_edge_records:state.generation.valid_edge_records}).slice(0,9000);
    $('invalid-data-preview').textContent = pretty(state.generation.invalid_records).slice(0,9000);
  }

  $('download-export').addEventListener('click', async () => {
    const button = $('download-export'); button.disabled = true; button.setAttribute('aria-busy','true'); button.textContent='جارٍ تجهيز الحزمة...';
    try {
      const blob = await api('/api/v1/exports/bundle', {method:'POST',body:JSON.stringify({
        generation_result:state.generation, validation:state.validation, business_rule_issues:state.issues,
        ai_analysis:state.aiAnalysis, ai_metadata:state.aiMetadata, compilation:state.compilation,
        business_rules_available:state.businessRulesAvailable, business_rules_enabled:state.businessRulesEnabled
      })});
      const url = URL.createObjectURL(blob); const anchor = document.createElement('a'); anchor.href=url; anchor.download='tawleed-export.zip';
      document.body.appendChild(anchor); anchor.click(); anchor.remove(); URL.revokeObjectURL(url); toast('تم تجهيز حزمة التصدير.', true);
    } catch (error) { toast(`تعذر تجهيز حزمة التصدير: ${error.message}`); }
    finally { button.disabled = false; button.removeAttribute('aria-busy'); button.innerHTML='تنزيل حزمة التصدير <span aria-hidden="true">↓</span>'; }
  });

  function resetWorkspace() {
    ['description','ddl','review-ddl'].forEach(id=>$(id).value='');
    $('api-key').type = 'password';
    $('api-key-toggle').setAttribute('aria-pressed', 'false');
    $('api-key-toggle').setAttribute('aria-label', 'إظهار مفتاح API');
    $('api-key-toggle').innerHTML = iconSvg('eye', 17);
    const keyStillPresent = Boolean($('api-key').value.trim());
    setAIConnectionStatus(keyStillPresent ? 'ready' : 'empty', keyStillPresent ? 'احتفظنا بإعداد المزود لهذه الجلسة فقط. أعد اختبار الاتصال إذا غيّرت المزود أو النموذج.' : 'أدخل مفتاح API ثم اختبر الاتصال.');
    updateAITestAvailability(); updateSourceInputGate();
    $('sql-file').value=''; $('sql-upload-block').dataset.state='empty'; $('file-name').textContent='لم يتم اختيار ملف';
    state.mode='sql'; state.sourceMode='combined'; state.analysis=null; state.metadata=null; state.schema=null; state.ddl='';
    state.proposedDdl=''; state.proposedSchema=null;
    state.generationRules={}; state.compilation=null; state.approved=false; state.aiAnalysis=null; state.aiMetadata=null;
    state.generation=null; state.validation=null; state.validationDetails=[]; state.validationSearch=''; state.validationStatus='all';
    state.issues=[]; state.metrics=null; state.overallStatus=null;
    state.reviewId=null; state.inputFingerprint=null; state.approvalId=null;
    state.workflowMode=null; state.selectedSuggestionIds=[]; state.supportBlockers=[]; state.schemaConsistencyIssues=[]; state.sourceAlignment=null;
    state.originalDdl=''; state.improvementDraft=null; state.preserveOriginalOnNextPrepare=false;
    state.businessRulesAvailable=false; state.businessRulesEnabled=true;
    $('sql-diagnostic-result').hidden=true;
    $('review-workflow-panel').hidden=true; $('improvement-draft-panel').hidden=true; $('schema-consistency-result').hidden=true; $('source-alignment-result').hidden=true;
    $('validation-search').value=''; $('validation-status-filter').value='all'; $('schema-table-inspector').hidden=true; setSourceMode('combined');
    updateDDLSize(); updateDashboard(); setPage('source'); if (!$('api-key').value.trim()) $('api-key').focus(); toast('تم إنشاء مساحة عمل جديدة. بقي إعداد AI الحالي ضمن جلسة الصفحة.', true);
  }

  const resetDialog = $('reset-confirm-dialog');
  $('reset-workspace').addEventListener('click', () => {
    if (typeof resetDialog.showModal === 'function') {
      resetDialog.showModal();
      $('cancel-reset').focus();
    } else if (window.confirm('بدء مساحة جديدة؟ ستُمسح نتائج الجلسة الحالية من الصفحة.')) resetWorkspace();
  });
  $('cancel-reset').addEventListener('click', () => resetDialog.close());
  $('confirm-reset').addEventListener('click', () => { resetDialog.close(); resetWorkspace(); });
  resetDialog.addEventListener('click', event => { if (event.target === resetDialog) resetDialog.close(); });

  loadMetadata();
  updateDashboard();
})();
