function button(parent, title, action) {
  const node = document.createElement("button");
  node.type = "button";
  node.textContent = title;
  node.onclick = action;
  parent.append(node);
  return node;
}

const icons = {
  heading: "M4 5v14m10-14v14M4 12h10m3-1 2 2 2-2",
  bold: "M6 12V4h7a4 4 0 0 1 0 8H6v8h8a4 4 0 0 0 0-8H6",
  italic: "M10 4h9M5 20h9m3-16L7 20",
  strike: "M17 7c-1-2-3-3-5-3-3 0-5 2-5 4 0 2 1 3 4 4m2 0c3 1 4 2 4 4 0 2-2 4-5 4-2 0-4-1-5-3M3 12h18",
  bullet: "M9 6h12M9 12h12M9 18h12M3 6h.01M3 12h.01M3 18h.01",
  numbered: "M10 6h11m-11 6h11m-11 6h11M4 3v5m-2 3c0-2 4-2 4 0 0 1-4 3-4 4h4m-4 3h4l-2 2h2v2H2",
  quote: "M5 6H3v6h5V7H5c0-2 1-3 3-4m8 3h-2v6h5V7h-3c0-2 1-3 3-4",
  rule: "M3 12h18",
  table: "M3 4h18v16H3zm0 5h18M3 14h18M12 4v16",
  code: "m8 6-6 6 6 6m8-12 6 6-6 6m-3-14-2 16",
  block: "M9 3H7a2 2 0 0 0-2 2v4c0 2-1 3-3 3 2 0 3 1 3 3v4a2 2 0 0 0 2 2h2m6-18h2a2 2 0 0 1 2 2v4c0 2 1 3 3 3-2 0-3 1-3 3v4a2 2 0 0 1-2 2h-2",
  admonition: "M4 3h16v14H9l-5 4zm8 4v4m0 3h.01",
  link: "m10 13 4-4m-5 6-2 2a3.5 3.5 0 0 1-5-5l4-4a3.5 3.5 0 0 1 5 0m2 1 2-2a3.5 3.5 0 0 1 5 5l-4 4a3.5 3.5 0 0 1-5 0",
  image: "M3 4h18v16H3zm0 13 5-5 4 4 3-3 6 6m-5-10h.01",
  video: "M3 5h18v14H3zm7 3 6 4-6 4z",
};

export function addToolbar(textarea, {language = "en", newPage = false, section = false, allowUploads = true} = {}) {
  const t = (english, spanish) => language.startsWith("es") ? spanish : english;
  const sourceLabel = t("MyST source", "Contenido MyST");
  if (!document.querySelector("link[data-sphinx-inline-toolbar]")) {
    const style = Object.assign(document.createElement("link"), {
      rel: "stylesheet", href: new URL("./toolbar.css", import.meta.url),
    });
    style.dataset.sphinxInlineToolbar = "";
    document.head.append(style);
  }
  const label = textarea.parentElement;
  textarea.setAttribute("aria-label", sourceLabel);
  const editor = document.createElement("div");
  editor.className = "sphinx-inline-editor";
  label.replaceWith(editor);
  const toolbar = document.createElement("div");
  toolbar.className = "sphinx-inline-toolbar";
  toolbar.setAttribute("role", "group");
  toolbar.setAttribute("aria-label", t("MyST tools", "Herramientas MyST"));
  const menu = document.createElement("div");
  menu.id = "sphinx-inline-tool-menu";
  menu.className = "sphinx-inline-tool-menu";
  menu.hidden = true;
  const status = document.createElement("p");
  status.className = "sphinx-inline-tool-status";
  status.setAttribute("role", "status");
  editor.append(toolbar, textarea, menu, status);
  let expanded;
  let group;
  const uploads = new Map();
  const text = t("text", "texto");
  const atxDepth = section ? textarea.value.match(/^#{1,6}(?=\s)/)?.[0].length : undefined;
  const sectionDepth = section ? atxDepth ?? 2 : 0;
  const sectionHeadingEnd = () => {
    if (!section) return 0;
    const newline = textarea.value.indexOf("\n");
    const end = atxDepth ? newline : textarea.value.indexOf("\n", newline + 1);
    return end < 0 ? textarea.value.length : end;
  };

  const images = async (content) => Object.fromEntries(await Promise.all(
    [...uploads].filter(([name]) => content.includes("images/" + name)).map(([name, file]) =>
      new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve([name, reader.result.split(",", 2)[1]]);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
      }),
    ),
  ));

  const selected = () => textarea.value.slice(textarea.selectionStart, textarea.selectionEnd);
  const selectedBlock = () => textarea.value.slice(Math.max(sectionHeadingEnd(), textarea.selectionStart), textarea.selectionEnd);
  const fenceFor = (value, minimum) => "`".repeat((value.match(/`+/g) || []).reduce(
    (length, run) => Math.max(length, run.length + 1), minimum,
  ));
  const escapeLabel = (value) => value.replace(/[\\`*_[\]{}<>!&]/g, "\\$&");
  const oneLine = (value) => value.trim().replace(/\s+/g, " ");

  function nextGroup() {
    group = document.createElement("div");
    group.className = "sphinx-inline-tool-group";
    toolbar.append(group);
  }

  function iconButton(icon, title, action) {
    const control = button(group, "", action);
    control.title = title;
    control.setAttribute("aria-label", title);
    control.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" ' +
      'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="' + icons[icon] + '"></path></svg>';
    return control;
  }

  function closeMenu() {
    expanded?.setAttribute("aria-expanded", "false");
    expanded = undefined;
    menu.replaceChildren();
    menu.hidden = true;
  }

  function insert(value, {block = false, select, range} = {}) {
    let [start, end] = range ?? [textarea.selectionStart, textarea.selectionEnd];
    if (block && start < sectionHeadingEnd()) {
      start = sectionHeadingEnd();
      end = Math.max(end, start);
    }
    const before = textarea.value.slice(0, start);
    const after = textarea.value.slice(end);
    const prefix = block && before ? "\n".repeat(2 - (before.match(/\n{1,2}$/)?.[0].length || 0)) : "";
    const suffix = block && after ? "\n".repeat(2 - (after.match(/^\n{1,2}/)?.[0].length || 0)) : "";
    closeMenu();
    status.textContent = "";
    textarea.focus();
    textarea.setSelectionRange(start, end);
    const replacement = prefix + value + suffix;
    // insertText keeps the edit in the browser's undo history.
    if (!document.execCommand?.("insertText", false, replacement)) {
      textarea.setRangeText(replacement, start, end, "end");
      textarea.dispatchEvent(new Event("input", {bubbles: true}));
    }
    if (select) {
      const selectionStart = start + prefix.length + select[0];
      textarea.setSelectionRange(selectionStart, selectionStart + select[1]);
    }
  }

  function wrap(open, close, placeholder) {
    const value = selected();
    const content = value.trim() || placeholder;
    const leading = value.match(/^\s*/)[0];
    const trailing = value.trim() ? value.match(/\s*$/)[0] : "";
    const start = leading + open;
    insert(start + content + close + trailing, {select: [start.length, content.length]});
  }

  function currentLines() {
    const {value, selectionStart, selectionEnd} = textarea;
    const start = selectionStart ? value.lastIndexOf("\n", selectionStart - 1) + 1 : 0;
    const following = value.indexOf("\n", Math.max(selectionStart, selectionEnd - 1));
    return [start, following < 0 ? value.length : following];
  }

  function prefixLines(prefix, placeholder, mark) {
    const range = currentLines();
    let [start, end] = range;
    if (section && start < sectionHeadingEnd()) {
      const titleEnd = sectionHeadingEnd() + 1;
      if (end < titleEnd) {
        insert(prefix(0) + placeholder, {block: true, select: [prefix(0).length, placeholder.length]});
        return;
      }
      start = titleEnd;
    }
    const content = textarea.value.slice(start, end);
    const lines = content.split("\n");
    let index = 0;
    const replacement = lines.map((line) => {
      if (!line.trim() && lines.length > 1) {
        index = 0;
        return line;
      }
      const [, indent, body] = mark && line.match(mark) || line.match(/^([ \t]*)(.*)$/);
      return indent + prefix(index++) + (body || placeholder);
    }).join("\n");
    insert(replacement, {
      range: [start, end],
      select: content ? [0, replacement.length] : [prefix(0).length, placeholder.length],
    });
  }

  function positionMenu(control) {
    const box = editor.getBoundingClientRect();
    const anchor = control.getBoundingClientRect();
    menu.style.left = "0";
    menu.style.top = anchor.bottom - box.top + 4 + "px";
    menu.style.left = Math.max(4, Math.min(anchor.left - box.left, box.width - menu.offsetWidth - 4)) + "px";
  }

  function dropdown(icon, title, build) {
    const control = iconButton(icon, title, () => {
      const wasOpen = expanded === control;
      closeMenu();
      if (wasOpen) return;
      expanded = control;
      expanded.setAttribute("aria-expanded", "true");
      menu.hidden = false;
      build(menu);
      positionMenu(control);
      menu.querySelector("input, button")?.focus({preventScroll: true});
    });
    control.setAttribute("aria-expanded", "false");
    control.setAttribute("aria-controls", menu.id);
    return control;
  }

  editor.addEventListener("focusout", (event) => {
    if (expanded && event.relatedTarget && !menu.contains(event.relatedTarget) && event.relatedTarget !== expanded) {
      closeMenu();
    }
  });
  editor.addEventListener("keydown", (event) => {
    if (expanded && event.key === "Escape") {
      event.preventDefault();
      const opener = expanded;
      closeMenu();
      opener.focus();
    }
  });

  function inputOption(title, apply, initial = "") {
    const row = document.createElement("div");
    row.className = "sphinx-inline-tool-input";
    const input = document.createElement("input");
    input.type = "text";
    input.setAttribute("aria-label", title);
    input.placeholder = title;
    input.value = initial;
    row.append(input);
    menu.append(row);
    const add = () => {
      if (!input.value.trim()) return input.focus();
      try {
        apply(input.value.trim());
      } catch (error) {
        input.setAttribute("aria-invalid", "true");
        status.textContent = error.message;
        input.focus();
      }
    };
    button(row, t("Insert", "Insertar"), add);
    input.oninput = () => {
      input.removeAttribute("aria-invalid");
      status.textContent = "";
    };
    input.onkeydown = (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        add();
      }
    };
  }

  function checkDestination(value, allowed) {
    const scheme = value.match(/^([a-z][a-z\d+.-]*):/i)?.[1].toLowerCase();
    if ((scheme && !allowed.includes(scheme)) || /[\u0000-\u001f\u007f]/.test(value)) {
      throw new Error(t("Enter a valid URL or relative path.", "Ingresá una URL o ruta relativa válida."));
    }
  }

  function image(path, alt) {
    checkDestination(path, ["http", "https"]);
    const opening = "~~~{image} " + path.replace(/[\\ ]/g, "\\$&") + "\n:alt: ";
    insert(opening + alt + "\n~~~", {block: true, select: [opening.length, alt.length]});
  }

  function addImage(file) {
    const kind = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}[file.type];
    if (!kind || file.size > 5_000_000) {
      status.textContent = t("Choose a PNG, JPEG, GIF, or WebP under 5 MB.", "Elegí un PNG, JPEG, GIF o WebP de hasta 5 MB.");
      return;
    }
    const basename = file.name.replace(/\.[^.]+$/, "");
    const slug = basename.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "")
      .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 70) || "image";
    const name = slug + "-" + crypto.randomUUID().slice(0, 8) + "." + kind;
    uploads.set(name, file);
    image("images/" + name, oneLine(selected()) || basename.replace(/[-_]+/g, " ") || t("Describe the image", "Describí la imagen"));
  }

  nextGroup();
  dropdown("heading", t("Heading", "Título"), (choices) => {
    const [start] = currentLines();
    const levels = sectionDepth ? (start < sectionHeadingEnd() ? [sectionDepth] :
      [2, 3, 4, 5, 6].filter(level => level > sectionDepth)) : newPage ? [2, 3, 4, 5, 6] : [1, 2, 3, 4, 5, 6];
    if (!levels.length) {
      choices.textContent = t("This section is already at the last heading level.", "Esta sección ya usa el último nivel de título.");
    }
    for (const level of levels) {
      button(choices, t("Heading", "Título") + " " + level, () => {
        if (sectionDepth && start < sectionHeadingEnd()) {
          closeMenu();
          textarea.focus();
          textarea.setSelectionRange(atxDepth ? atxDepth + 1 : 0, textarea.value.indexOf("\n"));
          return;
        }
        prefixLines(() => "#".repeat(level) + " ", t("Heading", "Título"), /^( {0,3})#{1,6}(?:[ \t]+|$)(.*)$/);
      });
    }
  });
  iconButton("bold", t("Bold", "Negrita"), () => wrap("**", "**", text));
  iconButton("italic", t("Italic", "Cursiva"), () => wrap("*", "*", text));
  iconButton("strike", t("Strikethrough", "Tachado"), () => wrap("<s>", "</s>", text));

  nextGroup();
  const listMarker = /^( *)(?:[-+*]|\d+[.)])[ \t]+(.*)$/;
  iconButton("bullet", t("Bulleted list", "Lista con viñetas"), () =>
    prefixLines(() => "- ", t("Item", "Elemento"), listMarker));
  iconButton("numbered", t("Numbered list", "Lista numerada"), () =>
    prefixLines(index => (index + 1) + ". ", t("Item", "Elemento"), listMarker));
  iconButton("quote", t("Quote", "Cita"), () => prefixLines(() => "> ", t("Quote", "Cita")));
  iconButton("rule", t("Horizontal rule", "Separador"), () => {
    const start = textarea.selectionEnd;
    insert("***", {block: true, range: [start, start]});
  });
  iconButton("table", t("Table", "Tabla"), () => {
    const first = t("Column 1", "Columna 1");
    const table = "| " + first + " | " + t("Column 2", "Columna 2") + " |\n| --- | --- |\n|  |  |";
    const start = textarea.selectionEnd;
    insert(table, {block: true, range: [start, start], select: [2, first.length]});
  });

  nextGroup();
  iconButton("code", t("Inline code", "Código en línea"), () => {
    const content = selected().trim();
    const fence = fenceFor(content, 1);
    const space = /^`|`$/.test(content) ? " " : "";
    wrap(fence + space, space + fence, t("code", "código"));
  });
  iconButton("block", t("Code block", "Bloque de código"), () => {
    const content = selectedBlock().trimEnd().replace(/^\n+/, "") || t("code", "código");
    const fence = fenceFor(content, 3);
    insert(fence + "\n" + content + "\n" + fence, {block: true, select: [fence.length + 1, content.length]});
  });
  dropdown("admonition", t("Admonition", "Admonición"), (choices) => {
    for (const [kind, title] of [
      ["note", t("Note", "Nota")], ["tip", t("Tip", "Consejo")], ["important", t("Important", "Importante")],
      ["warning", t("Warning", "Advertencia")], ["caution", t("Caution", "Precaución")],
      ["attention", t("Attention", "Atención")], ["hint", t("Hint", "Pista")],
      ["danger", t("Danger", "Peligro")], ["seealso", t("See also", "Ver también")],
    ]) {
      button(choices, title, () => {
        const content = selectedBlock().trim() || t("Write your message", "Escribí el mensaje");
        const fence = fenceFor(content, 3);
        const opening = fence + "{" + kind + "}\n";
        insert(opening + content + "\n" + fence, {block: true, select: [opening.length, content.length]});
      });
    }
  });

  nextGroup();
  dropdown("link", t("Link", "Enlace"), () => {
    const labelText = oneLine(selected());
    inputOption(t("URL or relative path", "URL o ruta relativa"), (url) => {
      checkDestination(url, ["http", "https", "mailto", "tel"]);
      const destination = url.replace(/[ <>\\]/g, encodeURIComponent).replace(/&/g, "&amp;");
      const labelValue = escapeLabel(labelText || t("link text", "texto del enlace"));
      insert("[" + labelValue + "](<" + destination + ">)", {select: !labelText && [1, labelValue.length]});
    });
  });
  const fileInput = document.createElement("input");
  fileInput.type = "file";
  fileInput.accept = "image/png,image/jpeg,image/gif,image/webp";
  fileInput.hidden = true;
  editor.append(fileInput);
  fileInput.onchange = () => {
    if (fileInput.files[0]) addImage(fileInput.files[0]);
    fileInput.value = "";
  };
  dropdown("image", t("Image", "Imagen"), (choices) => {
    const alt = oneLine(selected()) || t("Describe the image", "Describí la imagen");
    if (allowUploads) button(choices, t("Choose image…", "Elegir archivo…"), () => fileInput.click());
    button(choices, t("Use URL or path…", "Usar URL o ruta…"), () => {
      choices.replaceChildren();
      inputOption(t("Image URL or relative path", "URL o ruta de la imagen"), (url) => image(url, alt));
      positionMenu(expanded);
      choices.querySelector("input").focus();
    });
  });
  textarea.addEventListener("paste", (event) => {
    if (!allowUploads) return;
    const file = [...(event.clipboardData?.files ?? [])].find(item => item.type.startsWith("image/"));
    if (file) {
      event.preventDefault();
      addImage(file);
    }
  });
  dropdown("video", "YouTube", () => {
    inputOption(t("YouTube URL", "URL de YouTube"), (value) => {
      let id;
      const url = URL.canParse(value) ? new URL(value) : null;
      if (url && ["http:", "https:"].includes(url.protocol)) {
        const [, route, segment] = url.pathname.split("/");
        if (url.hostname === "youtu.be") id = route;
        else if (/^(?:(?:www|m)\.)?youtube(?:-nocookie)?\.com$/.test(url.hostname)) {
          if (route === "watch") id = url.searchParams.get("v");
          else if (["embed", "shorts", "live"].includes(route)) id = segment;
        }
      }
      if (!id || !/^[\w-]{11}$/.test(id)) {
        throw new Error(t("Enter a link to a YouTube video.", "Ingresá un enlace a un video de YouTube."));
      }
      const title = (oneLine(selected()) || t("YouTube video", "Video de YouTube"))
        .replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
      const opening = '<iframe src="https://www.youtube-nocookie.com/embed/' + id + '" title="';
      insert(opening + title + '" width="560" height="315" ' +
        'style="width:100%;max-width:560px;height:auto;aspect-ratio:16/9;border:0" ' +
        'loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>',
      {block: true, select: [opening.length, title.length]});
    });
  });
  return images;
}
