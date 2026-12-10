/* One inline Quill editor at a time; persistence is supplied by the grid. */
(() => {
  "use strict";
  const {t, message:errorMessage} = window.XLDBI18n;
  let current = null;
  let configured = false;

  function configure() {
    if (configured) return;
    for (const name of ["font", "size", "align"]) {
      const format = Quill.import(`attributors/style/${name}`);
      if (name !== "align") format.whitelist = null;
      Quill.register(format, true);
    }
    configured = true;
  }

  function storedText(node) {
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.tagName === 'BR') return '\n';
    if (['P', 'DIV'].includes(node.tagName) && node.childNodes.length === 1 && node.firstChild.tagName === 'BR') return '';
    const parts = [];
    let previousBlock = false;
    for (const child of node.childNodes) {
      const block = ['P', 'DIV'].includes(child.tagName);
      if (parts.length && (block || previousBlock)) parts.push('\n');
      parts.push(storedText(child));
      previousBlock = block;
    }
    return parts.join('');
  }

  function clipboardSpaces(delta, clipboard, Delta) {
    // Quill's copied HTML encodes ordinary spaces as &nbsp;. Match against
    // text/plain before restoring only those spaces, keeping genuine NBSPs.
    // Initial loading has no text/plain and must retain the saved characters.
    if (!clipboard?.html || typeof clipboard.text !== 'string'
        || !delta.ops.every(op => typeof op.insert === 'string')) return delta;
    const actual = delta.ops.map(op => op.insert).join('');
    if (!actual.includes('\u00a0')) return delta;
    let plain = clipboard.text.replace(/\r\n/g, '\n');
    // Clipboard HTML may include (or omit) one structural terminal newline.
    if (actual.length === plain.length + 1 && actual.endsWith('\n')) plain += '\n';
    else if (actual.length + 1 === plain.length && plain.endsWith('\n')) plain = plain.slice(0, -1);
    if (actual.length !== plain.length) return delta;
    for (let index = 0; index < actual.length; index++) {
      if (actual[index] !== plain[index] && !(actual[index] === '\u00a0' && plain[index] === ' ')) return delta;
    }
    let offset = 0;
    return new Delta(delta.ops.map(op => {
      const start = offset;
      offset += op.insert.length;
      return {...op, insert:op.insert.replace(/\u00a0/g, (space, index) => plain[start + index] === ' ' ? ' ' : space)};
    }));
  }

  function open(cell, { html, lineHeight, defaultColor = '#000000', normalizePastedFont = true, onSave, onFinish, onBeforeClose, onClose, warnings = [] }) {
    if (current || typeof Quill === "undefined") return false;
    configure();
    const element = cell.getElement();
    const cellStyle = getComputedStyle(element);
    const currentLineHeight = lineHeight || 1.6;
    const originalNodes = [...element.childNodes];
    const originalHeight = cell.getRow().getElement().style.height;
    const panel = document.createElement("div");
    panel.className = "cell-editor";
    panel.style.backgroundColor = cellStyle.backgroundColor;
    panel.setAttribute("role", "group");
    panel.setAttribute("aria-label", t("Edit cell"));
    const toolbar = document.createElement("div");
    toolbar.className = "cell-editor-toolbar";
    for (const [name, value, title] of [
      ["bold", "", t("Bold")], ["italic", "", t("Italic")],
      ["underline", "", t("Underline")], ["strike", "", t("Strikethrough")],
      ["script", "sub", t("Subscript")], ["script", "super", t("Superscript")],
      ["align", "", t("Align left")], ["align", "right", t("Align right")],
      ["align", "center", t("Align center")], ["align", "justify", t("Justify")],
    ]) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = `ql-${name}`;
      // Boolean toggles need no value attribute. Empty value means "reset"
      // to Quill, which is correct only for the explicit Align left control.
      if (value || name === 'align') button.value = value;
      button.title = title;
      button.setAttribute("aria-label", title);
      toolbar.append(button);
    }
    for (const name of ["color", "background"]) {
      const select = document.createElement("select");
      select.className = `ql-${name}`;
      select.setAttribute("aria-label", name === "color" ? t("Text color") : t("Highlight color"));
      toolbar.append(select);
    }
    const toolbarRow = document.createElement("div");
    toolbarRow.className = "cell-editor-toolbar-row";
    toolbarRow.append(toolbar);
    const notice = document.createElement('p');
    notice.className = 'cell-editor-notice';
    notice.setAttribute('role','status');
    function setWarnings(items) {
      notice.textContent = items.map(item => t(item.plain_table ? "{name} is editing row #{number}, column {column}." : item.same_row ? "{name} is editing another cell in this row ({label} #{number}, {column})." : "{name} is editing another row in this etymon ({label} #{number}, {column}).", {name:item.name, label:item.label, number:item.label_number, column:item.column_name})).join(' ');
      notice.hidden = items.length === 0;
    }
    setWarnings(warnings);
    const host = document.createElement("div");
    const actions = document.createElement("div");
    actions.className = "cell-editor-actions";
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = t("Close");
    close.title = t("Save changes and close (Ctrl+Enter)");
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.textContent = t("Cancel");
    const status = document.createElement("span");
    status.setAttribute("role", "status");
    actions.append(close, cancel, status);
    panel.append(notice, toolbarRow, host, actions);
    element.replaceChildren(panel);
    element.classList.add("is-editing");
    const quill = new Quill(host, {
      theme: "snow",
      formats: ["bold", "italic", "underline", "strike", "script", "font", "size", "color", "background", "align"],
      modules: { toolbar },
    });
    // Quill replaces color selects with focusable picker labels. Name those
    // generated controls too; the original select is hidden by the theme.
    for (const name of ['color', 'background']) {
      const picker = toolbar.querySelector(`.ql-picker.ql-${name}`);
      const label = picker?.querySelector('.ql-picker-label');
      const title = t(name === 'color' ? 'Text color' : 'Highlight color');
      label?.setAttribute('aria-label', title);
      if (label) label.title = title;
      picker?.querySelectorAll('.ql-picker-item').forEach(item => {
        item.setAttribute('aria-label', item.dataset.value
          ? t('Color {value}', {value:item.dataset.value}) : t('Default color'));
      });
    }
    const Delta = Quill.import("delta");
    // Workbook text uses pre-wrap: retain spaces, tabs and line breaks.
    quill.clipboard.addMatcher(Node.TEXT_NODE, node => new Delta().insert(node.data));
    quill.clipboard.addMatcher(Node.ELEMENT_NODE, (node, delta) => {
      const attributes = {};
      // The Excel converter uses text-decoration-line; Quill's default
      // clipboard matcher only recognizes the text-decoration shorthand.
      const decorations = node.style.textDecorationLine;
      if (decorations.includes("underline")) attributes.underline = true;
      if (decorations.includes("line-through")) attributes.strike = true;
      const script = { super: "super", sub: "sub" }[node.style.verticalAlign];
      if (script) {
        attributes.script = script;
        // Our saved HTML renders scripts with relative size. Quill's size
        // attributor otherwise retains the literal "smaller" as an invalid pt.
        if (node.style.fontSize === 'smaller') attributes.size = null;
      }
      return delta.compose(new Delta().retain(delta.length(), attributes));
    });
    const source = document.createElement("div");
    source.innerHTML = html;
    // The workbook's outer fill belongs to the whole cell, not to text runs.
    if (source.firstElementChild?.tagName === "DIV") source.firstElementChild.style.backgroundColor = "";
    let loaded = quill.clipboard.convert({ html: source.innerHTML });
    // Clipboard conversion may consume terminal line breaks as Quill's required
    // document newline. Keep every stored break, then supply that extra newline.
    const expected = storedText(source) + '\n';
    const actual = loaded.ops.map(op => op.insert).join('');
    const missing = expected.slice(actual.length);
    if (expected.startsWith(actual) && /^\n+$/.test(missing)) {
      const align = loaded.ops.at(-1)?.attributes?.align;
      loaded = loaded.insert(missing, align ? {align} : undefined);
    }
    quill.setContents(loaded, "silent");
    quill.root.style.lineHeight = String(currentLineHeight);
    // Inherit the row's default text color without coloring editor controls.
    // Explicit run colors continue to override it; the picker default restores it.
    quill.root.style.color = defaultColor;
    quill.root.style.fontFamily = '"Times New Roman", serif';
    quill.root.style.fontSize = '12pt';
    // Only future clipboard conversions are paste operations. Initial loading
    // above retains existing fonts/sizes and never silently normalizes a cell.
    const convert = quill.clipboard.convert.bind(quill.clipboard);
    quill.clipboard.convert = (...args) => {
      const delta = clipboardSpaces(convert(...args), args[0], Delta);
      if (!normalizePastedFont) return delta;
      return new Delta(delta.ops.map(op => {
        const attributes = {...op.attributes, font:'Times New Roman'};
        // Scripts inherit the 12 pt baseline and remain relatively smaller.
        if (attributes.script) delete attributes.size;
        else attributes.size = '12pt';
        return {...op, attributes};
      }));
    };
    const initial = JSON.stringify(quill.getContents());
    quill.history.clear();
    quill.root.setAttribute("aria-label", t("Cell contents"));
    quill.root.setAttribute("role", "textbox");
    quill.root.setAttribute("aria-multiline", "true");
    // Linguistic entries mix languages; leave spelling and wording to editors.
    quill.root.setAttribute("spellcheck", "false");
    quill.root.setAttribute("autocomplete", "off");
    quill.root.setAttribute("autocorrect", "off");
    quill.root.setAttribute("autocapitalize", "off");
    quill.root.setAttribute("writingsuggestions", "false");
    let saving = false;

    function restore() {
      onBeforeClose?.();
      current = null;
      element.classList.remove("is-editing");
      element.replaceChildren(...originalNodes);
      cell.getRow().getElement().style.height = originalHeight;
      onClose();
    }

    let lockLost = false;
    let lockMessage = "";

    async function finish(save = true) {
      if (saving) return false;
      if (!save || (JSON.stringify(quill.getContents()) === initial)) {
        saving = true;
        close.disabled = cancel.disabled = true;
        status.textContent = t('Closing…');
        try { await onFinish?.(save ? 'unchanged' : 'cancelled'); }
        finally { restore(); }
        return true;
      }
      if (lockLost) {
        status.textContent = lockMessage;
        return false;
      }
      saving = true;
      close.disabled = cancel.disabled = true;
      quill.enable(false);
      status.textContent = t("Saving…");
      try {
        await onSave(quill.getContents().ops, lineHeight ?? null);
        restore();
        return true;
      } catch (error) {
        status.textContent = errorMessage(error, "Could not save. Please try again.");
        return false;
      } finally {
        saving = false;
        close.disabled = lockLost;
        cancel.disabled = false;
        quill.enable(!lockLost);
        if (lockLost) status.textContent = lockMessage;
      }
    }

    const activeEditor = { finish, focus: () => quill.focus({ preventScroll: true }),
      warnings:setWarnings,
      loseLock(message) {
        lockLost = true;
        lockMessage = message;
        status.textContent = message;
        close.disabled = true;
        quill.enable(false);
        // The draft remains visible/selectable so it can be copied.
      },
      connectionWarning(message) { if (!lockLost && !saving) status.textContent = message; },
    };
    current = activeEditor;
    close.addEventListener("click", () => finish());
    cancel.addEventListener("click", () => finish(false));
    panel.addEventListener("keydown", event => {
      if (event.key === "Escape" || (event.key === "Enter" && (event.ctrlKey || event.metaKey))) {
        event.preventDefault();
        event.stopPropagation();
        finish(event.key !== "Escape");
      }
    });
    cell.getRow().normalizeHeight();
    // A native double-click selection can finish after the editor replaces the
    // cell. Give Quill an explicit caret, then repair focus after that event.
    function focusContents() {
      window.getSelection()?.removeAllRanges();
      quill.setSelection(Math.max(0, quill.getLength() - 1), 0, 'silent');
      quill.focus({ preventScroll: true });
    }
    focusContents();
    requestAnimationFrame(() => {
      if (current !== activeEditor) return;
      const selection = window.getSelection();
      if (document.activeElement !== quill.root || !quill.root.contains(selection?.anchorNode)) focusContents();
    });
    return activeEditor;
  }

  window.XLDBCellEditor = {
    open, get active() { return Boolean(current); },
    close: save => current?.finish(save), focus: () => current?.focus(),
  };
  document.addEventListener('keydown', event => {
    // Disabling Quill after a lost lease can move focus to the document body.
    // Escape must still cancel the retained draft from that focus position.
    if (event.key==='Escape' && current) {
      event.preventDefault();
      current.finish(false);
    }
  });
})();
