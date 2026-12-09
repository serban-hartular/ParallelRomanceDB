/* htmx owns the workspace; Tabulator owns the preserved grid inside it. */
(() => {
  "use strict";
  const {t, fetch:localizedFetch, error:interfaceError, message:errorMessage} = window.XLDBI18n;

  const preferences = new Map();
  const plainSorts = new Map();
  let active = null;
  let scrollbars = null;
  let resultsScrollbars = null;
  let resultsView = null;
  let updates = Promise.resolve();
  let resultsHidden = false;
  let workspaceBusy = false;
  let mutationBusy = false;
  let pendingFocus = null;
  let creationButton = null;
  let deletionTarget = null;
  let loginEntersEdit = true;
  let editorOpening = false;
  let viewPayload = null;
  let viewGeneration = 0;
  let liveTimer;
  let liveChecking = false;
  let livePending = false;
  let liveSwapState = null;

  function editing() { return window.XLDBCellEditor?.active; }

  function liveStatus(message = '') {
    const status = document.getElementById('live-update-status');
    if (!status) return;
    if (status.textContent !== message) status.textContent = message;
    status.hidden = !message;
  }

  function scheduleLiveCheck(delay = viewPayload?.refresh_ms || 5000) {
    clearTimeout(liveTimer);
    liveTimer = setTimeout(checkLiveChanges, delay);
  }

  function refreshBlocked() {
    return editing() || editorOpening || workspaceBusy || mutationBusy || active?.updating
      || document.querySelector('dialog[open]');
  }

  async function checkLiveChanges() {
    if (liveChecking) return;
    const payload = viewPayload;
    if (!payload) return;
    liveChecking = true;
    const generation = viewGeneration;
    const workspace = document.getElementById('workspace');
    try {
      if (document.visibilityState !== 'visible') return;
      const response = await localizedFetch(payload.urls.changes, {cache:'no-store', signal:AbortSignal.timeout(10000)});
      if (!response.ok) throw interfaceError(t('Change check failed'));
      const result = await response.json();
      if (generation !== viewGeneration) return;
      if (result.version === payload.content_version && result.collection_name === payload.collection_name) {
        if (!livePending) liveStatus();
        return;
      }
      livePending = true;
      if (refreshBlocked()) {
        liveStatus(editing() || editorOpening
          ? t('This collection has been updated. Changes will appear when you close the cell editor.')
          : t('This collection has been updated. Changes will appear when the current operation finishes.'));
        return;
      }
      // Describe this tab's applied search, not another tab's saved preferences
      // or text/filter choices the user has not submitted yet.
      const url = new URL(payload.urls.index, window.location.href);
      url.search = new URLSearchParams({live:'1', search:'1', q:payload.criteria.query,
        plaintext:payload.plaintext ? '1' : '0', editing:payload.edit_mode ? '1' : '0',
        diacritics:payload.criteria.diacritics ? '1' : '0', regex:payload.criteria.regex ? '1' : '0'});
      if (payload.etimon !== null) url.searchParams.set('etimon',payload.etimon);
      for (const name of ['label','column']) {
        for (const value of payload.criteria[name]) url.searchParams.append(name,value);
      }
      const refreshed = await localizedFetch(url, {headers:{'HX-Request':'true'},cache:'no-store',signal:AbortSignal.timeout(10000)});
      if (!refreshed.ok) throw interfaceError(t('Refresh failed'));
      const html = await refreshed.text();
      // A person may have navigated or opened an editor while the GET was in flight.
      if (generation !== viewGeneration || !workspace.isConnected || refreshBlocked()) return;
      const viewport = active?.element.querySelector('.tabulator-tableholder');
      liveSwapState = {
        etimon:payload.etimon,
        scroll:viewport ? {left:viewport.scrollLeft,top:viewport.scrollTop} : null,
        columns:active ? columnLayout(active) : new Map(),
        windowX:window.scrollX, windowY:window.scrollY,
      };
      workspaceBusy = true;
      try {
        htmx.swap(workspace,html,{swapStyle:'outerHTML',settleDelay:0});
        initialize();
        await updates;
      } finally {
        liveSwapState = null;
        workspaceBusy = false;
      }
    } catch (_) {
      if (generation === viewGeneration) liveStatus(t('Live updates are temporarily unavailable. Retrying automatically.'));
    } finally {
      liveChecking = false;
      scheduleLiveCheck();
    }
  }

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') checkLiveChanges();
  });
  window.addEventListener('online', () => checkLiveChanges());
  document.addEventListener('close', () => {
    if (livePending) scheduleLiveCheck(0);
  }, true);

  function restoreScroll(instance, position) {
    const viewport = instance.element.querySelector('.tabulator-tableholder');
    if (!viewport || !position) return;
    viewport.scrollLeft = position.left;
    viewport.scrollTop = position.top;
    scrollbars?.schedule();
  }

  function revealCell(instance, row, field) {
    const viewport = instance.element.querySelector('.tabulator-tableholder');
    const cell = row.getCell(field).getElement();
    const bounds = viewport.getBoundingClientRect();
    const rowBounds = row.getElement().getBoundingClientRect();
    viewport.scrollTop += rowBounds.top - bounds.top - Math.max(0, (viewport.clientHeight - rowBounds.height) / 2);
    const frozenWidth = instance.table.getColumns().filter(column => column.getDefinition().frozen && column.isVisible())
      .reduce((width, column) => width + column.getWidth(), 0);
    const cellBounds = cell.getBoundingClientRect();
    const available = viewport.clientWidth - frozenWidth;
    viewport.scrollLeft += cellBounds.left - bounds.left - frozenWidth - Math.max(0, (available - cellBounds.width) / 2);
    cell.tabIndex = -1;
    cell.focus({ preventScroll: true });
    scrollbars?.schedule();
  }

  function scrollToMatch(viewport, mark, frozenWidth, headerHeight = 0) {
    const target = mark?.getClientRects()[0];
    if (!viewport || !target) return;
    const bounds = viewport.getBoundingClientRect();
    // Center the first text fragment, including matches deep inside tall cells.
    // Change only this viewport; keep page scroll and keyboard focus untouched.
    viewport.scrollTop += target.top - bounds.top - headerHeight
      - Math.max(0, (viewport.clientHeight - headerHeight - target.height) / 2);
    viewport.scrollLeft += target.left - bounds.left - frozenWidth
      - Math.max(0, (viewport.clientWidth - frozenWidth - target.width) / 2);
    scrollbars?.schedule();
  }

  async function revealSearchMatch(instance) {
    let target = instance.payload.first_match;
    if (instance.payload.collection_type === 'plain') {
      target = null;
      for (const row of instance.table.getRows('active')) {
        const field = instance.payload.columns.find(c => row.getData().highlights?.[c.field]);
        if (field) { target = {row:row.getIndex(),field:field.field}; break; }
      }
    }
    if (!target) return;
    const row = instance.table.getRow(target.row);
    const column = instance.table.getColumn(target.field);
    if (!row || !column) return;
    if (!column.isVisible()) {
      // Search can reveal a hidden result without changing saved layout choices.
      // The caller keeps instance.updating true while this happens.
      column.show();
      redrawGrid(instance);
      instance.table.getRows().forEach(row => restoreRowHeight(instance, row));
    }
    await new Promise(requestAnimationFrame);
    if (active !== instance || !instance.element.isConnected) return;
    const frozenWidth = instance.table.getColumns()
      .filter(column => column.getDefinition().frozen && column.isVisible())
      .reduce((width, column) => width + column.getWidth(), 0);
    scrollToMatch(instance.element.querySelector('.tabulator-tableholder'),
      row.getCell(target.field).getElement().querySelector('mark.search-highlight'), frozenWidth);
    syncColumnChooser(instance);
  }

  function revealFallbackMatch(workspace, payload) {
    if (!payload.first_match) return;
    const table = workspace.querySelector('.etimon-table');
    const rowIndex = payload.rows.findIndex(row => row.id === payload.first_match.row);
    const columnIndex = payload.columns.findIndex(column => column.field === payload.first_match.field);
    const row = table?.tBodies[0]?.rows[rowIndex];
    const cell = row?.cells[columnIndex + (payload.collection_type === 'plain' ? 0 : 2)];
    if (!cell || columnIndex < 0) return;
    const frozenWidth = payload.collection_type === 'plain' ? 0 : row.cells[0].offsetWidth + row.cells[1].offsetWidth;
    scrollToMatch(workspace.querySelector('.table-fallback'),
      cell.querySelector('mark.search-highlight'), frozenWidth, table.tHead.offsetHeight);
  }

  async function editCell(instance, cell) {
    if (!instance.payload.edit_mode || editing() || workspaceBusy || mutationBusy || instance.updating) return;
    const editor = cell.getRow().getData().editors?.[cell.getField()];
    if (!editor) return;
    if (!window.XLDBCellEditor || typeof Quill === "undefined") {
      showError(t("The cell editor could not load. Reload the page to try again."));
      return;
    }
    const payload = instance.payload;
    const headers = {"Content-Type":"application/json", "X-CSRF-Token":payload.csrf};
    let acquired;
    let saved = false;
    let scrollPosition;
    let stopped = false;
    let heartbeatTimer;
    let expiryTimer;
    let leaseDeadline;
    let quillEditor;
    let heartbeatInFlight = false;
    function stopContact() {
      stopped = true;
      clearTimeout(heartbeatTimer);
      clearTimeout(expiryTimer);
    }
    function loseLock(message) {
      stopContact();
      message = message || t('Your editing lock expired.');
      if (!message.includes(t('Copy your draft'))) message += t(' Copy your draft, then cancel and reload.');
      quillEditor?.loseLock(message);
    }
    function setDeadline(duration, requestStarted) {
      // A conservative monotonic deadline avoids client/server clock skew.
      leaseDeadline = requestStarted + duration;
      clearTimeout(expiryTimer);
      expiryTimer = setTimeout(() => loseLock(), Math.max(0, leaseDeadline-performance.now()));
    }
    async function heartbeat() {
      if (stopped || heartbeatInFlight) return;
      clearTimeout(heartbeatTimer);
      if (performance.now() >= leaseDeadline) { loseLock(); return; }
      heartbeatInFlight = true;
      const requestStarted = performance.now();
      try {
        const response = await localizedFetch(payload.urls.edit_heartbeat, {
          method:'POST', headers, signal:AbortSignal.timeout(10000),
          body:JSON.stringify({lease:acquired.lease,token:editor.token}),
        });
        const result = await response.json().catch(() => ({}));
        if (stopped) return;
        if (!response.ok) {
          if ([401,403,409].includes(response.status)) {
            loseLock(result.error || t('Your edit login or lock ended. Copy your draft, then cancel and reload.'));
            return;
          }
          throw interfaceError(t('Could not renew the editing lock.'));
        }
        setDeadline(result.lease_ms,requestStarted);
        quillEditor?.warnings(result.warnings || []);
        quillEditor?.connectionWarning('');
      } catch (_) {
        quillEditor?.connectionWarning(t('Connection interrupted. Your draft is retained; reconnect before the editing lock expires.'));
      } finally {
        heartbeatInFlight = false;
        if (!stopped) heartbeatTimer = setTimeout(heartbeat, acquired.heartbeat_ms);
      }
    }
    async function release(outcome) {
      stopContact();
      try {
        await localizedFetch(payload.urls.edit_finish, {method:'POST',headers,keepalive:true,
          signal:AbortSignal.timeout(5000),body:JSON.stringify({lease:acquired.lease,outcome})});
      } catch (_) { /* An unreachable server releases the lease on expiry. */ }
    }
    const resumeContact = () => {
      if (document.visibilityState==='visible' && !stopped) heartbeat();
    };
    const leavePage = () => {
      stopContact();
      localizedFetch(payload.urls.edit_finish, {method:'POST',headers,keepalive:true,
        body:JSON.stringify({lease:acquired.lease,outcome:'cancelled'})}).catch(() => {});
    };
    editorOpening = mutationBusy = true;
    try {
      const requestStarted = performance.now();
      const response = await localizedFetch(payload.urls.edit_start,{method:'POST',headers,
        signal:AbortSignal.timeout(10000),body:JSON.stringify({token:editor.token})});
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw interfaceError(result.error || t('Could not open the cell editor.'));
      acquired = result;
      if (active!==instance) { await release('cancelled'); return; }
      const requestStatus = document.getElementById('request-status');
      requestStatus.classList.remove('is-error');
      requestStatus.textContent = '';
      quillEditor = window.XLDBCellEditor.open(cell, {
        html:acquired.html,
        lineHeight:acquired.line_height,
        defaultColor:cell.getRow().getData().default_text_color || '#000000',
        normalizePastedFont:payload.editor.normalize_pasted_font,
        warnings:acquired.warnings,
        async onSave(ops,lineHeight) {
          if (stopped || performance.now()>=leaseDeadline) {
            loseLock();
            throw interfaceError(t('Your editing lock expired. Copy your draft, then cancel and reload.'));
          }
          const response = await localizedFetch(payload.urls.cell, {
            method:'POST',headers,
            body:JSON.stringify({token:editor.token,lease:acquired.lease,ops,line_height:lineHeight}),
          });
          const result = await response.json().catch(() => ({}));
          if (!response.ok) {
            if ([401,403,409].includes(response.status)) loseLock(result.error);
            throw interfaceError(result.error || t('Could not save. Please try again.'));
          }
          saved = true;
          stopContact();
        },
        onFinish:release,
        onBeforeClose() {
          const viewport = instance.element.querySelector('.tabulator-tableholder');
          scrollPosition = {left:viewport.scrollLeft,top:viewport.scrollTop};
        },
        onClose() {
          stopContact();
          document.removeEventListener('visibilitychange',resumeContact);
          window.removeEventListener('pagehide',leavePage);
          document.getElementById('request-status').classList.remove('is-error');
          cell.getRow().normalizeHeight();
          restoreRowHeight(instance,cell.getRow());
          restoreScroll(instance,scrollPosition);
          scrollbars?.schedule();
          if (saved) {
            instance.editScroll = {...scrollPosition,etimon:payload.etimon};
            htmx.ajax('GET',payload.collection_type === 'plain' ? payload.urls.index : `${payload.urls.index}?etimon=${payload.etimon}`, {
              target:'#workspace',swap:'outerHTML',source:document.body,
            }).catch(() => { instance.editScroll = null; });
          } else if (livePending) scheduleLiveCheck(0);
        },
      });
      if (!quillEditor) { await release('cancelled'); return; }
      setDeadline(acquired.lease_ms,requestStarted);
      heartbeatTimer = setTimeout(heartbeat,acquired.heartbeat_ms);
      document.addEventListener('visibilitychange',resumeContact);
      window.addEventListener('pagehide',leavePage);
      scrollbars?.schedule();
    } catch (error) {
      if (acquired) await release('cancelled');
      showError(errorMessage(error, 'Could not reach the server. Please try again.'));
    } finally {
      editorOpening = mutationBusy = false;
    }
  }

  function settingsFor(dataset) {
    const key = `xldb.layout.v1.${dataset}`;
    if (!preferences.has(key)) {
      let saved = {};
      try {
        saved = JSON.parse(localStorage.getItem(key) || "{}");
      } catch (_) {
        // Keep the controls usable when browser storage is unavailable.
      }
      preferences.set(key, {
        key,
        columns: saved?.columns && typeof saved.columns === "object" ? saved.columns : {},
        heights: saved?.heights && typeof saved.heights === "object" ? saved.heights : {},
      });
    }
    return preferences.get(key);
  }

  function saveSettings(settings) {
    try {
      localStorage.setItem(settings.key, JSON.stringify({
        columns: settings.columns,
        heights: settings.heights,
      }));
    } catch (_) {
      // The in-memory preferences still survive searches and selections.
    }
  }

  function fieldKey(instance, field) {
    const column = instance.payload.columns.find(item => item.field === field);
    return column ? `content:${column.id ?? column.title}` : `meta:${field}`;
  }

  function columnLayout(instance) {
    return new Map(instance.table.getColumns().map(column => [fieldKey(instance, column.getField()),
      {width:column.getWidth(), visible:column.isVisible()}]));
  }

  function redrawGrid(instance, columns = columnLayout(instance)) {
    // Tabulator's forced fitData redraw reapplies definition widths, discarding
    // manual resizing. Restore actual widths before row heights/scroll positions.
    instance.table.redraw(true);
    instance.table.getColumns().forEach(column => {
      const previous = columns.get(fieldKey(instance, column.getField()));
      if (previous && column.getWidth() !== previous.width) column.setWidth(previous.width);
    });
  }

  function saveColumn(instance, column) {
    if (instance.updating) return;
    instance.settings.columns[fieldKey(instance, column.getField())] = {
      width: column.getWidth(),
      visible: column.isVisible(),
    };
    saveSettings(instance.settings);
    syncColumnChooser(instance);
  }

  function syncColumnChooser(instance) {
    const inputs = [...document.querySelectorAll("[data-grid-field]")];
    inputs.forEach(input => {
      const column = instance.table.getColumn(input.dataset.gridField);
      input.checked = column ? column.isVisible() : true;
    });
    const all = document.querySelector('[data-grid-all]');
    if (all) all.checked = inputs.length > 0 && inputs.every(input => input.checked);
  }

  function formatRow(instance, row) {
    const backgrounds = row.getData().backgrounds || {};
    // Paint the whole cell, including frozen identifiers and resized space.
    // Clear absent fills so replacing data cannot leave an old color behind.
    row.getCells().forEach(cell => {
      cell.getElement().style.backgroundColor = backgrounds[cell.getField()] || "";
      cell.getElement().style.color = cell.getField().startsWith('content_')
        ? row.getData().default_text_color || "" : "";
      cell.getElement().style.lineHeight = row.getData().editors?.[cell.getField()]?.line_height || "";
      cell.getElement().classList.toggle("is-empty", cell.getValue() === "");
    });
    restoreRowHeight(instance, row);
  }

  function restoreRowHeight(instance, row) {
    const heights = instance.settings.heights[String(instance.payload.etimon)] || {};
    const height = Number(heights[row.getIndex()]);
    if (Number.isFinite(height) && height >= 32 && height <= 20000) {
      // Tabulator 6.3.1 exposes resizing through its internal row object,
      // but has no public per-row setHeight API. Keep this adapter isolated
      // and recheck it when upgrading the pinned vendor version.
      row._getSelf().setHeight(height);
    }
  }

  function escapeTitle(text) {
    const span = document.createElement("span");
    span.textContent = text;
    return span.innerHTML;
  }

  function columnDefinitions(instance) {
    const definitions = [
      {
        title: t("Label"), field: "label", width: 180, minWidth: 100,
        frozen: true, variableHeight: true, cssClass: "grid-label",
        formatter(cell) {
          const row = cell.getRow().getData();
          const label = document.createElement('div');
          label.style.whiteSpace = 'pre-wrap';
          label.textContent = row.label;
          if (instance.payload.edit_mode && row.delete_token) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'delete-entry delete-row';
            button.textContent = t('Delete row');
            button.dataset.deleteRow = row.delete_token;
            button.dataset.rowLabel = row.label;
            button.dataset.rowNumber = row.label_number;
            button.setAttribute('aria-label', t("Delete row: {label} #{number}", {label:row.label, number:row.label_number}));
            label.appendChild(button);
          }
          return label;
        },
      },
      {
        title: t("No."), field: "label_number", width: 55, minWidth: 45,
        frozen: true, hozAlign: "center", cssClass: "grid-number",
      },
      ...instance.payload.columns.map(column => ({
        title: escapeTitle(column.title),
        field: column.field,
        width: 290,
        minWidth: 100,
        variableHeight: true,
        formatter(cell) {
          const element = document.createElement("div");
          element.className = "grid-content";
          const highlighted = cell.getRow().getData().highlights?.[column.field];
          if (instance.payload.plaintext) {
            element.classList.add("plain-content");
          }
          if (highlighted !== undefined) {
            // Marks are generated server-side from escaped cell text.
            element.innerHTML = highlighted;
          } else if (instance.payload.plaintext) {
            element.textContent = cell.getValue() ?? "";
          } else {
            // HTML comes from the workbook converter or validated Delta renderer.
            element.innerHTML = cell.getValue() || "";
          }
          return element;
        },
      })),
    ];
    if (instance.payload.collection_type === 'plain') {
      definitions.splice(0, 2);
      definitions.forEach(definition => {
        definition.sorter = (a,b,aRow,bRow) => {
          const field = definition.field;
          const left = aRow.getData().sort_values[field] || '';
          const right = bRow.getData().sort_values[field] || '';
          return left < right ? -1 : left > right ? 1 : 0;
        };
      });
      if (instance.payload.edit_mode) definitions.push({title:'',field:'row_actions',width:115,minWidth:100,
        formatter(cell) {
          const row = cell.getRow().getData();
          const button = document.createElement('button');
          button.type = 'button'; button.className = 'delete-entry delete-row';
          button.dataset.deleteRow = row.delete_token; button.dataset.rowNumber = row.label_number;
          button.textContent = t('Delete row'); return button;
        }});
    }
    return definitions.map(definition => {
      const saved = instance.settings.columns[fieldKey(instance, definition.field)] || {};
      const width = Number(saved.width);
      if (Number.isFinite(width) && width >= definition.minWidth && width <= 2000) {
        definition.width = width;
      }
      // The identifying columns always remain visible.
      definition.visible = definition.frozen || saved.visible !== false;
      return definition;
    });
  }

  function createGrid(element, payload) {
    const instance = {
      element, payload, settings: settingsFor(payload.dataset),
      signature: JSON.stringify(payload.columns), updating: true,
    };
    instance.ready = new Promise(resolve => { instance.resolveReady = resolve; });
    element.hidden = false;
    instance.table = new Tabulator(element, {
      data: payload.rows,
      columns: columnDefinitions(instance),
      index: "id",
      height: "100%",
      layout: "fitData",
      renderVertical: "basic",
      resizableRows: true,
      columnDefaults: { headerSort: false, resizable: "header", vertAlign: "top" },
      rowFormatter: row => formatRow(instance, row),
    });
    instance.table.on("tableBuilt", instance.resolveReady);
    instance.table.on("cellDblClick", (event, cell) => {
      if (instance.payload.edit_mode && cell.getRow().getData().editors?.[cell.getField()]) event.preventDefault();
      editCell(instance, cell);
    });
    instance.table.on("renderComplete", () => scrollbars?.schedule());
    instance.table.on("columnResized", column => {
      saveColumn(instance, column);
      instance.table.getRows().forEach(row => restoreRowHeight(instance, row));
      scrollbars?.schedule();
    });
    instance.table.on("columnVisibilityChanged", column => {
      saveColumn(instance, column);
      instance.table.getRows().forEach(row => restoreRowHeight(instance, row));
      scrollbars?.schedule();
    });
    instance.table.on("rowResized", row => {
      if (instance.updating) return;
      const number = String(instance.payload.etimon);
      const heights = instance.settings.heights[number] ||= {};
      heights[row.getIndex()] = Math.max(32, Math.round(row.getElement().offsetHeight));
      saveSettings(instance.settings);
    });
    return instance;
  }

  function destroyGrid() {
    if (active) {
      active.resolveReady();
      active.table.destroy();
      active = null;
    }
  }

  function showError(message) {
    const status = document.getElementById("request-status");
    if (status) {
      status.textContent = message;
      status.classList.add("is-error");
    }
  }

  function updateFilterSummary(filter) {
    const count = filter.querySelectorAll('input[type="checkbox"]:checked').length;
    filter.querySelector("[data-filter-summary]").textContent = count ? t("{count} selected", {count}) : t("All");
  }

  function bindScrollbars(workspace, viewport) {
    scrollbars?.destroy();
    scrollbars = null;
    if (viewport && typeof window.XLDBScrollbars === "function") {
      scrollbars = new window.XLDBScrollbars(workspace.querySelector(".table-frame"), viewport);
    }
  }

  function bindResultsScrollbars(workspace) {
    resultsScrollbars?.destroy();
    resultsScrollbars = null;
    const viewport = workspace?.querySelector("#results-viewport");
    if (viewport && typeof window.XLDBScrollbars === "function") {
      resultsScrollbars = new window.XLDBScrollbars(workspace.querySelector(".results-scroll-frame"), viewport);
    }
  }

  async function renderWorkspace(workspace, reset = false, liveView = null) {
    if (!workspace?.isConnected) return;
    bindScrollbars(null, null);
    const payload = JSON.parse(workspace.querySelector(".workspace-data").textContent);
    viewPayload = payload;
    livePending = false;
    liveStatus(liveView && liveView.etimon !== payload.etimon
      ? t('The displayed etymon was removed or no longer matches your search. The results have been updated.') : '');
    scheduleLiveCheck();
    document.querySelector('[data-toggle-edit]').setAttribute('aria-pressed', String(payload.edit_mode));
    document.querySelector('[data-editor-name]').textContent = payload.auth.name || '';
    document.querySelector('[data-editor-identity]').title = payload.auth.name || '';
    document.querySelectorAll('[data-editor-identity], [data-sign-out], [data-change-editor]').forEach(element => {
      element.hidden = !payload.auth.authenticated;
    });
    document.querySelector('[data-add-etymon]').hidden = !payload.edit_mode || payload.collection_type === 'plain';
    document.querySelectorAll('[data-language-switch]').forEach(link => {
      const next = new URL(payload.urls.index, window.location.href);
      next.search = new URLSearchParams({search:'1', q:payload.criteria.query,
        plaintext:payload.plaintext ? '1' : '0', editing:payload.edit_mode ? '1' : '0',
        diacritics:payload.criteria.diacritics ? '1' : '0', regex:payload.criteria.regex ? '1' : '0'});
      if (payload.etimon !== null) next.searchParams.set('etimon', payload.etimon);
      for (const name of ['label','column']) {
        for (const value of payload.criteria[name]) next.searchParams.append(name, value);
      }
      const url = new URL(link.href);
      url.searchParams.set('next', next.pathname + next.search);
      link.href = url.href;
    });
    document.querySelector('.collection-count').textContent = t(payload.collection_type === 'plain' ? "Rows in the collection: {count}" : "Etymons in the collection: {count}", {count:payload.total});
    document.title = payload.title;
    const chooser = document.getElementById('collection-select');
    if (chooser) {
      chooser.replaceChildren(...payload.collection_options.map(item => {
        const option = document.createElement('option');
        option.value = item.url;
        option.textContent = item.name;
        option.selected = item.id === payload.dataset;
        return option;
      }));
      chooser.dataset.current = chooser.value;
    }
    const brand = document.querySelector('.brand');
    const source = brand.querySelector('span');
    source.textContent = payload.collection_name;
    source.title = source.textContent;
    brand.setAttribute('aria-label', t(payload.collection_type === 'plain' ? 'Parallel Words, {source}, show all rows' : 'Parallel Words, {source}, show all etymons', {source:payload.collection_name}));
    brand.href = `${payload.urls.index}?reset=1`;
    brand.setAttribute('hx-get', brand.getAttribute('href'));
    document.querySelector('[data-export-excel]').href = `${payload.urls.export}?choose=1`;
    document.querySelector('[data-initial-column-label]').textContent = t("Text for {column}", {column:payload.initial_column});
    const clear = document.querySelector('.clear-link');
    clear.href = `${payload.urls.index}?reset=1`;
    clear.setAttribute('hx-get', clear.getAttribute('href'));
    document.querySelector('.search-form').action = payload.urls.index;
    document.querySelector('.search-form').setAttribute('hx-get', payload.urls.index);
    const form = document.querySelector(".search-form");
    if (!liveView) {
      form.elements.q.value = payload.criteria.query;
      form.elements.diacritics.checked = payload.criteria.diacritics;
      form.elements.regex.checked = payload.criteria.regex;
    }
    if (!liveView || (form.elements.q.value === payload.criteria.query
        && form.elements.diacritics.checked === payload.criteria.diacritics
        && form.elements.regex.checked === payload.criteria.regex)) {
      const feedback = document.getElementById('search-feedback');
      feedback.textContent = payload.search_error || payload.search_notice || '';
      feedback.hidden = !feedback.textContent;
      feedback.classList.toggle('is-error', !!payload.search_error);
      feedback.setAttribute('role',payload.search_error ? 'alert' : 'status');
    }
    form.querySelectorAll("[data-search-filter]").forEach(filter => {
      const existing = [...filter.querySelectorAll('input[type="checkbox"]')];
      const options = payload.filters[filter.dataset.searchFilter];
      // Leave focused controls, open menus and unsubmitted choices alone.
      if (liveView && JSON.stringify(existing.map(input => input.value)) === JSON.stringify(options)) return;
      const selected = new Set(liveView ? existing.filter(input => input.checked).map(input => input.value)
        : payload.criteria[filter.dataset.searchFilter]);
      const fieldset = filter.querySelector('fieldset');
      fieldset.querySelectorAll('label').forEach(label => label.remove());
      for (const value of payload.filters[filter.dataset.searchFilter]) {
        const label = document.createElement('label');
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.name = filter.dataset.searchFilter;
        input.value = value;
        label.append(input, document.createTextNode(` ${value}`));
        fieldset.insertBefore(label, fieldset.querySelector('p'));
      }
      filter.querySelectorAll('input[type="checkbox"]').forEach(input => {
        input.checked = selected.has(input.value);
      });
      updateFilterSummary(filter);
      if (!liveView) filter.open = false;
    });

    htmx.process(document.querySelector(".site-header"));
    htmx.process(document.querySelector(".search-panel"));
    const element = document.getElementById("etimon-grid");
    if (!element) {
      destroyGrid();
      return;
    }
    if (typeof Tabulator === "undefined") {
      bindScrollbars(workspace, workspace.querySelector(".table-fallback"));
      if (!liveView) revealFallbackMatch(workspace, payload);
      showError(t("Interactive table unavailable. The standard table is shown."));
      return;
    }
    if (active && (active.element !== element || active.payload.dataset !== payload.dataset)) destroyGrid();
    const previousEtimon = active?.payload.etimon;
    const isNew = !active;
    if (isNew) active = createGrid(element, payload);
    const instance = active;
    await instance.ready;
    if (!workspace.isConnected || active !== instance) return;
    instance.updating = true;
    try {
      // Capture before replacing data/definitions; stable column identities also
      // retain widths through plain-table renames, moves, additions and deletions.
      const columns = reset ? new Map() : liveView?.columns || columnLayout(instance);
      instance.payload = payload;
      const signature = JSON.stringify(payload.columns);
      if (reset || signature !== instance.signature) {
        instance.table.setColumns(columnDefinitions(instance));
        instance.signature = signature;
      }
      if (!isNew || reset) await instance.table.replaceData(payload.rows);
      if (payload.collection_type === 'plain') {
        const sort = plainSorts.get(payload.dataset);
        const valid = sort && payload.columns.some(c => c.field === sort.field);
        if (valid) instance.table.setSort(sort.field, sort.dir);
        else { instance.table.clearSort(); plainSorts.delete(payload.dataset); }
        const chooser = workspace.querySelector('[data-plain-sort]');
        if (chooser) chooser.value = valid ? sort.field : '';
        workspace.querySelector('[data-sort-direction]').value = valid ? sort.dir : 'asc';
      }
      element.closest(".detail-panel").classList.add("grid-active");
      // The preserved element has just moved into the new workspace.
      redrawGrid(instance, columns);
      if (liveView) {
        instance.table.getColumns().forEach(column => {
          const previous = liveView.columns.get(fieldKey(instance,column.getField()));
          if (!previous) return;
          if (column.getDefinition().frozen || previous.visible) column.show();
          else column.hide();
        });
      }
      instance.table.getRows().forEach(row => restoreRowHeight(instance, row));
      syncColumnChooser(instance);
      if (previousEtimon !== payload.etimon) {
        element.querySelector(".tabulator-tableholder").scrollTop = 0;
      }
      bindScrollbars(workspace, element.querySelector(".tabulator-tableholder"));
      const position = instance.editScroll;
      instance.editScroll = null;
      if (position?.etimon === payload.etimon) restoreScroll(instance, position);
      if (liveView?.etimon === payload.etimon) restoreScroll(instance,liveView.scroll);
      if (liveView) window.scrollTo(liveView.windowX,liveView.windowY);
      if (pendingFocus?.etimon === payload.etimon) {
        const location = pendingFocus;
        pendingFocus = null;
        const identity = payload.rows.find(row => row.label === location.label && row.label_number === location.label_number)?.id;
        const row = identity ? instance.table.getRow(identity) : null;
        const column = payload.columns.find(item => item.title === payload.initial_column);
        if (row && column) {
          // Reveal the configured initial-entry column for the new row.
          const targetColumn = instance.table.getColumn(column.field);
          targetColumn.show();
          await new Promise(requestAnimationFrame);
          revealCell(instance, row, column.field);
        }
      } else if (!liveView && !position && !reset && (
          isNew || previousEtimon !== payload.etimon || workspace.dataset.revealResults === 'true')) {
        await revealSearchMatch(instance);
      }
    } finally {
      instance.updating = false;
    }
  }

  function scheduleWorkspace(workspace, reset = false, liveView = null) {
    updates = updates.catch(() => {}).then(() => renderWorkspace(workspace, reset, liveView)).catch(error => {
      console.error(t("Could not update the etimon grid"), error);
      showError(t("The interactive table could not update. Please reload the page."));
    });
  }

  function syncResultsPanel(workspace) {
    if (!workspace.querySelector("#results-panel")) return;
    workspace.classList.add("results-ready");
    workspace.classList.toggle("results-hidden", resultsHidden);
    workspace.querySelector("#results-panel").hidden = resultsHidden;
    const toggle = workspace.querySelector("[data-toggle-results]");
    const label = resultsHidden ? t("Show etymons") : t("Hide etymons");
    toggle.hidden = false;
    toggle.setAttribute("aria-expanded", String(!resultsHidden));
    toggle.setAttribute("aria-label", label);
    toggle.title = label;
    toggle.querySelector("[data-results-toggle-icon]").textContent = resultsHidden ? "»" : "«";
    resultsScrollbars?.schedule();
  }

  function rememberResultsPosition(workspace) {
    const viewport = workspace?.querySelector('#results-viewport');
    // Hidden panels report zero dimensions/scroll. Keep their last visible view.
    if (!viewport?.clientHeight) return;
    const payload = JSON.parse(workspace.querySelector('.workspace-data').textContent);
    resultsView = {dataset:payload.dataset, criteria:JSON.stringify(payload.criteria),
      etimon:payload.etimon, top:viewport.scrollTop};
  }

  function restoreResultsPosition(workspace, newWorkspace = false) {
    const viewport = workspace.querySelector('#results-viewport');
    if (!viewport?.clientHeight) return;
    const payload = JSON.parse(workspace.querySelector('.workspace-data').textContent);
    const sameResults = resultsView?.dataset === payload.dataset
      && resultsView.criteria === JSON.stringify(payload.criteria)
      && !(newWorkspace && workspace.dataset.revealResults === 'true');
    viewport.scrollTop = sameResults ? resultsView.top : 0;
    // Keep an intentionally scrolled-away list during edits/live refreshes.
    // Initial loads and navigation reveal the selection only if it is offscreen.
    if (!sameResults || resultsView.etimon !== payload.etimon) {
      const selected = viewport.querySelector('.etimon-link[aria-current="true"]');
      if (selected) {
        const bounds = viewport.getBoundingClientRect(), item = selected.getBoundingClientRect();
        if (item.top < bounds.top || item.height > viewport.clientHeight) viewport.scrollTop += item.top - bounds.top;
        else if (item.bottom > bounds.top + viewport.clientHeight) viewport.scrollTop += item.bottom - bounds.top - viewport.clientHeight;
      }
    }
    rememberResultsPosition(workspace);
    resultsScrollbars?.schedule();
  }

  function initialize() {
    const clearQuery = document.querySelector('[data-clear-query]');
    if (clearQuery) {
      clearQuery.hidden = false;
      clearQuery.closest('.query-input').classList.add('has-clear-button');
    }
    const workspace = document.getElementById("workspace");
    if (workspace && !workspace.dataset.initialized) {
      viewGeneration++;
      if (workspace.dataset.revealResults === "true") resultsHidden = false;
      syncResultsPanel(workspace);
      bindResultsScrollbars(workspace);
      restoreResultsPosition(workspace, true);
      workspace.dataset.initialized = "true";
      scheduleWorkspace(workspace, false, liveSwapState);
    }
  }

  document.addEventListener("change", event => {
    if (event.target.closest('[data-export-form]')) {
      const form = event.target.closest('form');
      form.querySelector('[type="submit"]').disabled = !form.querySelector('[name="collection"]:checked');
      return;
    }
    if (event.target.id === 'collection-select') {
      const chooser = event.target;
      if (editing() || mutationBusy || workspaceBusy || active?.updating) {
        chooser.value = chooser.dataset.current;
        showError(t('Close or cancel the cell editor before switching collections.'));
        window.XLDBCellEditor?.focus();
        return;
      }
      window.location.assign(chooser.value);
      return;
    }

    const filter = event.target.closest("[data-search-filter]");
    if (filter) updateFilterSummary(filter);
    if (!event.target.matches("[data-grid-field], [data-grid-all]") || !active) return;
    if (active.updating) {
      syncColumnChooser(active);
      return;
    }
    if (editing()) {
      syncColumnChooser(active);
      showError(t("Close or cancel the cell editor before changing the table layout."));
      return;
    }
    const visible = event.target.checked;
    const fields = event.target.matches('[data-grid-all]')
      ? active.payload.columns.map(column => column.field) : [event.target.dataset.gridField];
    fields.forEach(field => {
      const column = active.table.getColumn(field);
      if (column) visible ? column.show() : column.hide();
    });
    syncColumnChooser(active);
  });

  document.addEventListener("click", event => {
    if (event.target.closest('[data-clear-query]')) {
      const query = document.getElementById('query');
      query.value = '';
      query.dispatchEvent(new Event('input', {bubbles:true}));
      query.focus();
      return;
    }
    if (event.target.closest('[data-cancel-export]')) {
      document.getElementById('export-dialog').close();
      return;
    }
    if (event.target.closest('[data-export-excel]') && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      if (editing() || editorOpening || mutationBusy || workspaceBusy || active?.updating) {
        showError(t('Close or cancel the cell editor and wait for the current operation before exporting.'));
        window.XLDBCellEditor?.focus();
        return;
      }
      const payload = JSON.parse(document.querySelector('.workspace-data').textContent);
      const dialog = document.getElementById('export-dialog');
      const form = dialog.querySelector('form');
      form.action = payload.urls.export;
      const choices = payload.collection_options.length ? payload.collection_options : [{id:payload.dataset,name:payload.collection_name}];
      form.querySelectorAll('.export-choices label').forEach(element => element.remove());
      choices.forEach(item => {
        const label = document.createElement('label'), checkbox = document.createElement('input'), name = document.createElement('span');
        checkbox.type = 'checkbox'; checkbox.name = 'collection'; checkbox.value = item.id;
        checkbox.checked = item.id === payload.dataset;
        name.textContent = item.name;
        label.append(checkbox,name); form.querySelector('.export-choices').append(label);
      });
      form.querySelector('[type="submit"]').disabled = false;
      dialog.showModal();
      form.querySelector('[name="collection"]:checked')?.focus();
      return;
    }
    if (event.target.closest('[data-language-switch]') && (editing() || editorOpening || mutationBusy || workspaceBusy || active?.updating)) {
      event.preventDefault();
      showError(t('Close or cancel the cell editor and wait for the current operation before changing language.'));
      window.XLDBCellEditor?.focus();
      return;
    }
    if (event.target.closest('[data-admin-link]') && (editing() || editorOpening || mutationBusy || workspaceBusy || active?.updating)) {
      event.preventDefault();
      showError(t('Close or cancel the cell editor and wait for the current operation before opening administration.'));
      window.XLDBCellEditor?.focus();
      return;
    }
    const authentication = event.target.closest('[data-sign-out], [data-change-editor]');
    if (authentication) {
      event.preventDefault();
      if (editing()) {
        showError(t('Close or cancel the cell editor before signing out or changing editor.'));
        window.XLDBCellEditor.focus();
        return;
      }
      if (mutationBusy || workspaceBusy || active?.updating) return;
      if (authentication.matches('[data-sign-out]')) signOut(authentication);
      else {
        const payload = JSON.parse(document.querySelector('.workspace-data').textContent);
        openLogin(payload.edit_mode);
      }
      return;
    }
    const deletion = event.target.closest('[data-delete-row], [data-delete-etymon]');
    if (deletion) {
      event.preventDefault();
      if (editing()) {
        showError(t('Close or cancel the cell editor before deleting an item.'));
        window.XLDBCellEditor.focus();
        return;
      }
      if (mutationBusy || workspaceBusy || active?.updating) return;
      const payload = JSON.parse(document.querySelector('.workspace-data').textContent);
      if (!payload.edit_mode) return;
      deletionTarget = { token: deletion.dataset.deleteRow || payload.delete_etymon_token, csrf: payload.csrf,
        etimon: payload.etimon, urls:payload.urls, row: deletion.hasAttribute('data-delete-row') };
      const dialog = document.getElementById('delete-entry-dialog');
      dialog.querySelector('form').reset();
      dialog.querySelector('[type="submit"]').disabled = true;
      dialog.querySelector('.deletion-error').textContent = '';
      dialog.querySelector('#delete-entry-description').textContent = payload.collection_type === 'plain'
        ? t('Delete row #{number}?', {number:deletion.dataset.rowNumber}) : deletionTarget.row
        ? t("Delete {label} #{number} from etymon {etymon}: {name}?", {label:deletion.dataset.rowLabel, number:deletion.dataset.rowNumber, etymon:payload.etimon, name:payload.etymon_name})
        : t("Delete etymon {etymon}: {name}, including ALL its rows?", {etymon:payload.etimon, name:payload.etymon_name});
      dialog.showModal();
      dialog.querySelector('[data-cancel-delete]').focus();
      return;
    }
    const operation = event.target.closest('[data-toggle-edit], [data-add-row], [data-add-etymon]');
    if (operation) {
      event.preventDefault();
      if (editing()) {
        showError(t('Close or cancel the cell editor before switching mode or adding entries.'));
        window.XLDBCellEditor.focus();
        return;
      }
      if (!mutationBusy && !workspaceBusy && !active?.updating) {
        if (operation.matches('[data-toggle-edit]')) {
          const payload = JSON.parse(document.querySelector('.workspace-data').textContent);
          if (!payload.edit_mode && !payload.auth.authenticated) openLogin(true);
          else changeEntries(operation);
        }
        else {
          creationButton = operation;
          operation.closest('.add-row-menu')?.removeAttribute('open');
          const dialog = document.getElementById('create-entry-dialog');
          dialog.querySelector('form').reset();
          const text = dialog.querySelector('textarea');
          text.value = t('[To be added]');
          dialog.querySelector('.creation-error').textContent = '';
          dialog.querySelector('h2').textContent = operation.matches('[data-add-row]') ? t('Add row') : t('Add etymon');
          dialog.showModal();
          text.focus();
          text.select();
        }
      }
      return;
    }
    if (editing() && event.target.closest("[data-toggle-results], [data-reset-layout], [data-export-excel], .add-row-menu")) {
      event.preventDefault();
      showError(t("Close or cancel the cell editor before exporting or changing the table layout."));
      window.XLDBCellEditor.focus();
      return;
    }
    document.querySelectorAll("details[open]").forEach(details => {
      if (!details.contains(event.target)) details.open = false;
    });
    if (event.target.closest("[data-toggle-results]")) {
      const workspace = document.getElementById("workspace");
      if (!resultsHidden) rememberResultsPosition(workspace);
      resultsHidden = !resultsHidden;
      syncResultsPanel(workspace);
      if (!resultsHidden) restoreResultsPosition(workspace);
      if (active && !active.updating) {
        redrawGrid(active);
        active.table.getRows().forEach(row => restoreRowHeight(active, row));
      }
      scrollbars?.schedule();
      return;
    }
    const clearFilter = event.target.closest("[data-clear-filter]");
    if (clearFilter) {
      const filter = clearFilter.closest("[data-search-filter]");
      filter.querySelectorAll('input[type="checkbox"]').forEach(input => { input.checked = false; });
      updateFilterSummary(filter);
    }
    if (!event.target.closest("[data-reset-layout]") || !active) return;
    active.settings.columns = {};
    active.settings.heights = {};
    saveSettings(active.settings);
    scheduleWorkspace(document.getElementById("workspace"), true);
  });

  function openLogin(enterEdit) {
    const payload = JSON.parse(document.querySelector('.workspace-data').textContent);
    if (!payload.auth.configured) {
      showError(t('Editing is not available yet. Ask the administrator to set the edit password.'));
      return;
    }
    loginEntersEdit = enterEdit;
    const dialog = document.getElementById('editor-login-dialog');
    dialog.querySelector('form').reset();
    dialog.querySelector('.login-error').textContent = '';
    dialog.showModal();
    dialog.querySelector('#editor-name').focus();
  }

  async function refreshWorkspace(payload) {
    await htmx.ajax('GET', payload.urls.index, {target:'#workspace', swap:'outerHTML', source:document.body});
    await updates;
  }

  async function signOut(button) {
    const payload = JSON.parse(document.querySelector('.workspace-data').textContent);
    mutationBusy = true;
    button.disabled = true;
    try {
      const response = await localizedFetch(payload.auth.logout_url, {
        method:'POST', headers:{'X-CSRF-Token':payload.csrf},
      });
      const result = await response.json();
      if (!response.ok) throw interfaceError(result.error || t('Could not sign out.'));
      await refreshWorkspace(payload);
    } catch (error) {
      showError(errorMessage(error, 'Could not reach the server.'));
    } finally {
      mutationBusy = false;
      button.disabled = false;
    }
  }

  document.addEventListener('submit', async event => {
    if (event.target.matches('[data-export-form]')) {
      if (!event.target.querySelector('[name="collection"]:checked') || editing() || editorOpening || mutationBusy || workspaceBusy) {
        event.preventDefault();
        return;
      }
      document.getElementById('export-dialog').close();
      return;
    }
    if (event.target.id !== 'editor-login-form') return;
    event.preventDefault();
    if (mutationBusy) return;
    const dialog = document.getElementById('editor-login-dialog');
    const password = dialog.querySelector('#editor-password');
    const payload = JSON.parse(document.querySelector('.workspace-data').textContent);
    const submit = event.target.querySelector('[type="submit"]');
    mutationBusy = true;
    submit.disabled = true;
    dialog.querySelector('.login-error').textContent = '';
    try {
      const response = await localizedFetch(payload.auth.login_url, {
        method:'POST', headers:{'Content-Type':'application/json', 'X-CSRF-Token':payload.csrf},
        body:JSON.stringify({name:dialog.querySelector('#editor-name').value, password:password.value}),
      });
      const result = await response.json();
      password.value = '';
      if (!response.ok) throw interfaceError(result.error || t('Could not sign in.'));
      const modeResponse = await localizedFetch(payload.urls.mode, {
        method:'POST', headers:{'Content-Type':'application/json', 'X-CSRF-Token':payload.csrf},
        body:JSON.stringify({edit_mode:loginEntersEdit}),
      });
      if (!modeResponse.ok) {
        const failure = await modeResponse.json();
        throw interfaceError(failure.error || t('Could not change mode.'));
      }
      dialog.close();
      await refreshWorkspace(payload);
    } catch (error) {
      password.value = '';
      dialog.querySelector('.login-error').textContent = errorMessage(error, 'Could not reach the server.');
      password.focus();
    } finally {
      mutationBusy = false;
      submit.disabled = false;
    }
  });
  document.addEventListener('click', event => {
    if (event.target.closest('[data-cancel-login]') && !mutationBusy) document.getElementById('editor-login-dialog').close();
  });
  document.getElementById('editor-login-dialog')?.addEventListener('close', event => {
    event.target.querySelector('form').reset();
  });


  function updateColumnForm() {
    const form = document.getElementById('column-form');
    if (!form) return;
    const operation = form.elements.operation.value;
    form.querySelector('[data-column-target]').hidden = operation === 'append';
    form.querySelector('[data-column-name]').hidden = !['append','rename'].includes(operation);
    form.querySelector('[data-column-position]').hidden = operation !== 'reorder';
    form.querySelector('[data-column-delete-warning]').hidden = operation !== 'delete';
    form.elements.name.required = ['append','rename'].includes(operation);
    form.elements.confirmation.required = operation === 'delete';
    if (operation === 'rename') {
      form.elements.name.value = form.elements.column_id.selectedOptions[0]?.textContent || '';
    }
  }
  document.addEventListener('change', event => {
    if (event.target.matches('[data-plain-sort], [data-sort-direction]') && active) {
      if (editing()) { window.XLDBCellEditor.focus(); return; }
      const workspace = document.getElementById('workspace');
      const field = workspace.querySelector('[data-plain-sort]').value;
      const dir = workspace.querySelector('[data-sort-direction]').value;
      if (field) { plainSorts.set(active.payload.dataset,{field,dir}); active.table.setSort(field,dir); }
      else { plainSorts.delete(active.payload.dataset); active.table.clearSort(); }
      revealSearchMatch(active);
    }
    if (event.target.closest('#column-form') && event.target.matches('[name="operation"], [name="column_id"]')) updateColumnForm();
  });
  let columnTarget = null;
  document.addEventListener('click', event => {
    if (event.target.closest('[data-cancel-columns]') && !mutationBusy) document.getElementById('column-dialog').close();
    if (!event.target.closest('[data-manage-columns]')) return;
    if (editing()) { showError(t('Close all cell editors in this collection before changing columns.')); window.XLDBCellEditor.focus(); return; }
    if (mutationBusy || workspaceBusy || active?.updating) return;
    columnTarget = viewPayload;
    const dialog = document.getElementById('column-dialog');
    const form = dialog.querySelector('form'); form.reset();
    for (const name of ['column_id','position']) {
      form.elements[name].replaceChildren(...columnTarget.columns.map((column,index) => {
        const option = document.createElement('option');
        option.value = name === 'column_id' ? column.id : index;
        option.textContent = name === 'column_id' ? column.title : String(index+1);
        return option;
      }));
    }
    form.querySelector('.column-error').textContent = '';
    updateColumnForm(); dialog.showModal();
  });
  document.addEventListener('submit', async event => {
    if (event.target.id !== 'column-form') return;
    event.preventDefault();
    if (mutationBusy || !columnTarget) return;
    const form = event.target, payload = columnTarget;
    const operation = form.elements.operation.value;
    const column_id = Number(form.elements.column_id.value);
    let order = payload.columns.map(c => c.id);
    if (operation === 'reorder') {
      order = order.filter(id => id !== column_id);
      order.splice(Number(form.elements.position.value),0,column_id);
    }
    const body = {operation,column_id,order,name:form.elements.name.value,
      confirmation:form.elements.confirmation.value,version:payload.structure_version,content_version:payload.content_version};
    mutationBusy = true; form.querySelector('[type="submit"]').disabled = true;
    try {
      const response = await localizedFetch(payload.urls.columns,{method:'POST',
        headers:{'Content-Type':'application/json','X-CSRF-Token':payload.csrf,'X-Editor-Session':payload.auth.identity},
        body:JSON.stringify(body)});
      const result = await response.json();
      if (!response.ok) throw interfaceError(result.error || t('Could not update the collection.'));
      document.getElementById('column-dialog').close();
      await refreshWorkspace(payload);
    } catch (error) {
      form.querySelector('.column-error').textContent = errorMessage(error,'Could not reach the server. Please try again.');
    } finally { mutationBusy = false; form.querySelector('[type="submit"]').disabled = false; }
  });

  async function changeEntries(button) {
    const payload = JSON.parse(document.querySelector('.workspace-data').textContent);
    const mode = button.matches('[data-toggle-edit]');
    const addRow = button.matches('[data-add-row]');
    const path = mode ? payload.urls.mode : addRow ? payload.urls.rows : payload.urls.etymons;
    const body = mode ? { edit_mode: !payload.edit_mode } : addRow ? {
      etimon: payload.etimon, label: button.dataset.rowLabel,
    } : {};
    if (!mode) body.text = document.getElementById('create-entry-text').value;
    if (!mode && payload.collection_type === 'plain') body.version = payload.structure_version;
    mutationBusy = true;
    button.disabled = true;
    try {
      const response = await localizedFetch(path, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': payload.csrf,
          'X-Editor-Session': payload.auth.identity || '' },
        body: JSON.stringify(body),
      });
      const result = await response.json().catch(() => ({}));
      if (mode && result.authentication_required) {
        openLogin(true);
        return;
      }
      if (!response.ok) throw interfaceError(result.error || t('Could not update the collection.'));
      if (!mode) {
        pendingFocus = result;
        document.getElementById('create-entry-dialog').close();
      }
      await htmx.ajax('GET', result.etimon ? `${payload.urls.index}?etimon=${result.etimon}` : payload.urls.index, {
        target: '#workspace', swap: 'outerHTML', source: document.body,
      });
      await updates;
    } catch (error) {
      pendingFocus = null;
      showError(errorMessage(error, 'Could not reach the server. Please try again.'));
      document.querySelector('.creation-error').textContent = errorMessage(error, 'Could not reach the server. Please try again.');
    } finally {
      mutationBusy = false;
      button.disabled = false;
    }
  }

  document.addEventListener('submit', async event => {
    if (event.target.id !== 'create-entry-form') return;
    event.preventDefault();
    if (mutationBusy) return;
    const text = document.getElementById('create-entry-text');
    if (!text.value.trim()) {
      document.querySelector('.creation-error').textContent = t('Enter text before creating an entry.');
      text.focus();
      return;
    }
    event.target.querySelector('[type="submit"]').disabled = true;
    try { await changeEntries(creationButton); }
    finally { event.target.querySelector('[type="submit"]').disabled = false; }
  });
  document.addEventListener('click', event => {
    if (event.target.closest('[data-cancel-entry]') && !mutationBusy) document.getElementById('create-entry-dialog').close();
  });
  document.addEventListener('cancel', event => {
    if (['create-entry-dialog', 'delete-entry-dialog', 'editor-login-dialog','column-dialog'].includes(event.target.id) && mutationBusy) event.preventDefault();
  }, true);

  document.addEventListener('input', event => {
    if (event.target.id === 'delete-entry-confirmation') {
      document.querySelector('#delete-entry-form [type="submit"]').disabled = mutationBusy || event.target.value !== 'DELETE';
    }
  });
  document.addEventListener('click', event => {
    if (event.target.closest('[data-cancel-delete]') && !mutationBusy) document.getElementById('delete-entry-dialog').close();
  });
  document.addEventListener('submit', async event => {
    if (event.target.id !== 'delete-entry-form') return;
    event.preventDefault();
    if (mutationBusy || !deletionTarget || document.getElementById('delete-entry-confirmation').value !== 'DELETE') return;
    const target = deletionTarget;
    const dialog = document.getElementById('delete-entry-dialog');
    const submit = event.target.querySelector('[type="submit"]');
    mutationBusy = true;
    submit.disabled = true;
    try {
      const response = await localizedFetch(target.urls.trash, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': target.csrf },
        body: JSON.stringify({ token: target.token, confirmation: 'DELETE' }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw interfaceError(result.error || t('Could not move the item to Trash.'));
      dialog.close();
      if (target.row && active) {
        const viewport = active.element.querySelector('.tabulator-tableholder');
        active.editScroll = { etimon: target.etimon, left: viewport.scrollLeft, top: viewport.scrollTop };
      }
      await htmx.ajax('GET', target.row ? `${target.urls.index}?etimon=${target.etimon}` : target.urls.index, {
        target: '#workspace', swap: 'outerHTML', source: document.body,
      });
      await updates;
    } catch (error) {
      dialog.querySelector('.deletion-error').textContent = errorMessage(error, 'Could not reach the server.');
      showError(errorMessage(error, 'Could not reach the server.'));
    } finally {
      mutationBusy = false;
      submit.disabled = document.getElementById('delete-entry-confirmation').value !== 'DELETE';
    }
  });

  document.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    const details = event.target.closest("details[open]");
    if (details) {
      details.open = false;
      details.querySelector("summary").focus();
    }
  });

  document.addEventListener('input', event => {
    if (event.target.closest('.query-field')) document.getElementById('search-feedback').hidden = true;
  });

  document.addEventListener("htmx:load", initialize);
  document.addEventListener("htmx:beforeCleanupElement", event => {
    if (event.detail.elt.id === 'workspace') rememberResultsPosition(event.detail.elt);
    if (resultsScrollbars && event.detail.elt === resultsScrollbars.frame) bindResultsScrollbars(null);
    if (scrollbars && event.detail.elt === scrollbars.frame) bindScrollbars(null, null);
    if (active && event.detail.elt === active.element) destroyGrid();
  });
  document.addEventListener("htmx:beforeRequest", event => {
    if (editorOpening) {
      event.preventDefault();
      showError(t('Wait for the cell editor to open before navigating or searching.'));
      return;
    }
    if (editing()) {
      event.preventDefault();
      showError(t("Close or cancel the cell editor before navigating or searching."));
      window.XLDBCellEditor.focus();
      return;
    }
    workspaceBusy = true;
    const status = document.getElementById("request-status");
    status.textContent = t("Updating…");
    status.classList.remove("is-error");
    document.getElementById("workspace").setAttribute("aria-busy", "true");
  });
  document.addEventListener("htmx:afterRequest", () => {
    workspaceBusy = false;
    document.getElementById("workspace").removeAttribute("aria-busy");
  });
  document.addEventListener("htmx:responseError", () => showError(t("The search could not complete. Please try again.")));
  document.addEventListener("htmx:sendError", () => showError(t("Could not reach the server. Please try again.")));

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initialize);
  } else {
    initialize();
  }
})();
