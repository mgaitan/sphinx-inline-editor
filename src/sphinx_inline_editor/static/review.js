const blockSelector = "p,li,dd,dt,td,th,pre,h1,h2,h3,h4,h5,h6";
const excluded = "button,.headerlink,.sie-review,script,style";
const reviewIcons = {
  comment: "M4 4h16v12H9l-5 4z",
  add: "M4 4h16v12H9l-5 4zm5 6h6m-3-3v6",
  close: "m6 6 12 12M18 6 6 18",
  back: "M20 12H4m7-7-7 7 7 7",
  send: "m3 4 18 8-18 8 4-8zm4 8h14",
  refresh: "M20 11a8 8 0 1 0-2 7m2-13v6h-6",
  copy: "M8 8h12v12H8zM4 16V4h12",
  reattach: "m9 15 6-6m-8 8-2 2a3 3 0 0 1-4-4l4-4a3 3 0 0 1 4 0m6-2 2-2a3 3 0 0 1 4 4l-4 4a3 3 0 0 1-4 0",
  resolve: "m5 12 4 4 10-10",
  discard: "M4 6h16m-11 0V4h6v2M6 6l1 14h10l1-14m-8 4v6m4-6v6",
  adjust: "m4 20 5-1L20 8l-4-4L5 15zm10-14 4 4",
};
const compact = (text) => text.trim().replace(/\s+/g, " ");
const element = (node) => node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;

function textParts(block) {
  const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
  const parts = [];
  let text = "";
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (node.parentElement.closest(excluded) || node.parentElement.closest(blockSelector) !== block) continue;
    parts.push({node, start: text.length});
    text += node.data;
  }
  return {text, parts};
}

function matchPassage(article, anchor, revision) {
  const section = anchor.section ? document.getElementById(anchor.section) : article;
  if (!section) return null;
  const blocks = [...section.querySelectorAll(blockSelector)];
  const full = blocks.filter((block) => compact(textParts(block).text) === compact(anchor.block));
  const original = revision === anchor.revision && blocks[anchor.block_index];
  const matches = full.includes(original) ? [original] : full.length ? full : blocks.filter((block) =>
    compact(textParts(block).text).includes(compact(anchor.quote))
  );
  if (matches.length !== 1) return null;
  const block = matches[0];
  const {text, parts} = textParts(block);
  let start = text.indexOf(anchor.quote);
  if (full.length && anchor.offset !== null) {
    const originalOffset = anchor.offset + text.length - text.trimStart().length;
    if (text.startsWith(anchor.quote, originalOffset)) start = originalOffset;
  } else if (start >= 0 && text.indexOf(anchor.quote, start + 1) >= 0) {
    start = -1;
  }
  const end = start + anchor.quote.length;
  if (start < 0) return {block};
  const first = parts.findLast((part) => part.start <= start);
  const last = parts.findLast((part) => part.start < end);
  if (!first || !last) return {block};
  const range = new Range();
  range.setStart(first.node, start - first.start);
  range.setEnd(last.node, end - last.start);
  return {block, range};
}

export function mountReview(editor, {mcp = true, events} = {}) {
  const {config, sections, article, bar, button, request, openForm, formatMyST, saved} = editor;
  if (!config.doc) return;
  const t = (en, es) => config.language?.startsWith("es") ? es : en;
  document.head.append(Object.assign(document.createElement("link"), {
    rel: "stylesheet", href: new URL("./review.css", import.meta.url),
  }));

  function icon(name, label, parent, action) {
    const node = button("", parent, action);
    node.className = "sie-review-icon";
    node.title = label;
    node.setAttribute("aria-label", label);
    node.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="' + reviewIcons[name] + '"/></svg>';
    return node;
  }

  const rail = document.createElement("aside");
  rail.className = "sie-review sie-review-rail";
  rail.setAttribute("aria-label", t("Page comments", "Comentarios del artículo"));
  rail.hidden = true;
  const header = document.createElement("header");
  const title = document.createElement("h2");
  title.textContent = t("Comments", "Comentarios");
  header.append(title);
  const close = icon("close", t("Close", "Cerrar"), header, () => {
    rail.hidden = true;
    active = undefined;
    updateReattach = undefined;
    position();
    (opener?.isConnected && !opener.hidden ? opener : jump).focus({preventScroll: true});
  });
  const body = document.createElement("div");
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  rail.append(header, body, status);
  const overlay = document.createElement("div");
  overlay.className = "sie-review sie-review-overlay";
  document.body.append(overlay, rail);

  let state, active, opener, selection, snapshot, updateReattach, shownThread;
  let markers = [];
  let busy = false;
  let syncing = false;
  let refreshQueued = false;
  const commentLabel = t("Add comment", "Comentar selección");
  const commentsLabel = t("Comments", "Comentarios");
  const jump = icon("comment", commentsLabel, bar, () => list(jump));
  jump.classList.add("sie-review-jump");
  const count = document.createElement("span");
  count.setAttribute("aria-hidden", "true");
  jump.append(count);
  const create = icon("add", commentLabel, overlay, () => selection && compose(selection.anchor));
  create.classList.add("sie-review-add");
  create.hidden = true;
  create.addEventListener("pointerdown", (event) => event.preventDefault());

  function capture() {
    const current = window.getSelection();
    selection = undefined;
    if (current && !current.isCollapsed && current.rangeCount) {
      const range = current.getRangeAt(0);
      const start = element(range.startContainer);
      const end = element(range.endContainer);
      const block = start?.closest(blockSelector);
      if (block && article.contains(block) && block === end?.closest(blockSelector) &&
          !start.closest(excluded) && !end.closest(excluded) && !block.closest("form")) {
        const quote = range.toString().trim();
        const full = textParts(block).text;
        if (quote && compact(full).includes(compact(quote))) {
          let section = block.closest("section");
          while (section && !Object.hasOwn(sections, section.id)) section = section.parentElement.closest("section");
          const prefix = range.cloneRange();
          prefix.selectNodeContents(block);
          prefix.setEnd(range.startContainer, range.startOffset);
          const offset = prefix.toString().length + range.toString().length - range.toString().trimStart().length
            - (full.length - full.trimStart().length);
          selection = {range: range.cloneRange(), anchor: {
            section: section?.id || "", line: section ? String(sections[section.id]) : "",
            revision: config.revision, block: full.trim(), quote, offset: String(offset),
            block_index: String([...(section || article).querySelectorAll(blockSelector)].indexOf(block)),
          }};
        }
      }
    }
    position();
  }

  function place(node, rect, x, panel) {
    node.hidden = !rect || rect.bottom < 0 || rect.top > window.innerHeight;
    if (node.hidden) return;
    const width = node.offsetWidth;
    const height = node.offsetHeight;
    let left = Math.max(6, Math.min(x, window.innerWidth - width - 6));
    let top = Math.max(6, Math.min(rect.top, window.innerHeight - height - 6));
    if (panel && left < panel.right && left + width > panel.left && top < panel.bottom && top + height > panel.top) {
      const beside = panel.left - width - 8;
      if (beside >= 6) left = beside;
      else top = Math.max(6, panel.top - height - 8);
    }
    node.style.left = left + "px";
    node.style.top = top + "px";
  }

  function position() {
    const rect = state?.editable && selection?.range.getBoundingClientRect();
    const panel = rail.hidden ? undefined : rail.getBoundingClientRect();
    place(create, rect, rect?.right + 8, panel);
    updateReattach?.(state?.editable ? selection?.anchor : undefined);
    const right = article.getBoundingClientRect().right + 8;
    for (const {node, passage} of markers) {
      place(node, passage.block.isConnected && (passage.range || passage.block).getBoundingClientRect(), right, panel);
    }
  }

  document.addEventListener("selectionchange", capture);
  window.addEventListener("scroll", position, {passive: true, capture: true});
  window.addEventListener("resize", position);

  async function refresh() {
    state = await request({kind: "review", doc: config.doc});
    const open = state.comments.filter((comment) => comment.status === "open");
    count.textContent = open.length ? String(open.length) : "";
    jump.setAttribute("aria-label", open.length ? commentsLabel + " (" + open.length + ")" : commentsLabel);
    jump.title = jump.getAttribute("aria-label");
    const current = JSON.stringify(open);
    if (current !== snapshot) {
      snapshot = current;
      renderMarkers(open);
    }
    position();
    return state;
  }

  function renderMarkers(comments) {
    for (const {node} of markers) node.remove();
    markers = [];
    const highlights = typeof Highlight === "function" ? new Highlight() : null;
    const grouped = new Map();
    for (const item of comments) {
      const passage = matchPassage(article, item.anchor, config.revision);
      if (!passage) continue;
      if (passage.range) highlights?.add(passage.range);
      const group = grouped.get(passage.block) || {passage, items: []};
      group.items.push(item);
      grouped.set(passage.block, group);
    }
    for (const {items, passage} of grouped.values()) {
      const label = items.length === 1 ? t("Read comment", "Ver comentario") : items.length + " " + commentsLabel;
      const node = icon("comment", label, overlay, () => items.length === 1 ? thread(items[0].id, node) : list(node));
      node.classList.add("sie-review-marker");
      if (items.length > 1) node.append(String(items.length));
      markers.push({node, passage});
    }
    if (highlights) CSS.highlights.set("sie-editor-passage", highlights);
  }

  const post = (action, data) => request({action, batch: state.batch, ...data}, "POST");

  async function run(operation) {
    if (busy) return;
    busy = true;
    body.inert = true;
    status.textContent = "";
    try {
      await operation();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      body.inert = false;
      busy = false;
      if (refreshQueued) syncComments();
    }
  }

  function openPanel(from) {
    if (rail.hidden) {
      opener = from;
      rail.hidden = false;
      close.focus({preventScroll: true});
      position();
    }
  }

  function append(kind, text, parent = body) {
    const node = document.createElement(kind);
    node.textContent = text;
    parent.append(node);
    return node;
  }

  function textField(label, text, action) {
    const form = append("form", "");
    const input = document.createElement("textarea");
    input.setAttribute("aria-label", label);
    input.placeholder = label;
    input.maxLength = 6000;
    input.required = true;
    form.append(input);
    icon("send", text, form, null).type = "submit";
    form.onsubmit = (event) => {
      event.preventDefault();
      const value = input.value.trim();
      if (value) run(() => action(value));
    };
    return input;
  }

  function compose(anchor) {
    openPanel(create);
    updateReattach = undefined;
    selection = undefined;
    position();
    active = undefined;
    body.replaceChildren();
    status.textContent = "";
    append("blockquote", anchor.quote);
    textField(t("Write a comment", "Escribí un comentario"), t("Comment", "Comentar"), async (message) => {
      const result = await post("review_create", {doc: config.doc, ...anchor, message});
      renderThread(result.id, await refresh());
    }).focus({preventScroll: true});
  }

  function list(from) {
    openPanel(from);
    active = undefined;
    updateReattach = undefined;
    run(async () => {
      const {comments} = await refresh();
      body.replaceChildren();
      if (!comments.length) status.textContent = t("There are no comments yet.", "Todavía no hay comentarios.");
      for (const comment of comments) {
        const prefix = comment.status === "resolved" ? t("Resolved", "Resuelto") + " · " : "";
        button(prefix + comment.anchor.quote, body, () => thread(comment.id)).className = "sie-review-list-item";
      }
    });
  }

  function thread(id, from) {
    openPanel(from);
    updateReattach = undefined;
    run(async () => renderThread(id, await refresh()));
  }

  function reattach(id) {
    active = undefined;
    body.replaceChildren();
    status.textContent = "";
    append("p", t("Select the new passage, then confirm the move here.", "Seleccioná el nuevo pasaje y confirmá el cambio en este panel."));
    const quote = append("blockquote", "");
    const actions = append("div", "");
    actions.className = "sie-review-actions";
    button(t("Cancel", "Cancelar"), actions, () => thread(id));
    const confirm = button(t("Move comment", "Mover comentario"), actions, () => {
      const anchor = selection?.anchor;
      if (!anchor) return;
      run(async () => {
        await post("review_reanchor", {comment_id: id, ...anchor});
        updateReattach = undefined;
        renderThread(id, await refresh());
      });
    });
    confirm.addEventListener("pointerdown", (event) => event.preventDefault());
    updateReattach = (anchor) => {
      const text = anchor?.quote || "";
      if (quote.textContent !== text) quote.textContent = text;
      quote.hidden = !anchor;
      confirm.disabled = !anchor;
    };
    updateReattach(state?.editable ? selection?.anchor : undefined);
  }

  function renderThread(id, {comments, editable, validated}) {
    const comment = comments.find((item) => item.id === id);
    if (!comment) throw new Error(t("This comment is no longer in the batch.", "El comentario ya no está en el lote."));
    active = id;
    shownThread = JSON.stringify([comment, editable, validated]);
    body.replaceChildren();
    icon("back", t("All comments", "Todos los comentarios"), body, () => list(jump));
    append("blockquote", comment.anchor.quote);
    append("p", comment.message);
    for (const reply of comment.replies) {
      const row = append("p", "");
      append("strong", reply.author, row);
      row.append(document.createElement("br"), reply.message);
    }
    if (comment.proposal) renderProposal(comment, editable, validated);
    if (!editable || comment.status !== "open") return;
    if (comment.agent_pending) {
      append("p", t("Waiting for the agent…", "Esperando al agente…")).setAttribute("role", "status");
    }
    textField(t("Reply…", "Responder…"), t("Reply", "Responder"), async (value) => {
      await post("review_reply", {comment_id: id, message: value});
      renderThread(id, await refresh());
    });
    const actions = append("div", "");
    actions.className = "sie-review-actions";
    icon("refresh", t("Refresh", "Actualizar"), actions, () => thread(id));
    if (mcp) icon("copy", t("Copy request for agent", "Copiar pedido para el agente"), actions, () => copyRequest(comment));
    icon("reattach", t("Reattach", "Volver a anclar"), actions, () => reattach(id));
    icon("resolve", t("Resolve", "Resolver"), actions, () => run(async () => {
      await post("review_resolve", {comment_id: id});
      renderThread(id, await refresh());
    }));
  }

  function renderProposal(comment, editable, validated) {
    const {id, proposal} = comment;
    const details = append("details", "");
    append("summary", proposal.summary, details);
    append("pre", proposal.diff, details).tabIndex = 0;
    if (proposal.stale) append("p", t("The page changed. Ask for a current proposal.", "El artículo cambió. Pedí una propuesta actualizada."));
    if (!editable || comment.status !== "open" || proposal.status !== "pending") return;
    const data = {comment_id: id, proposal_id: proposal.id};
    const actions = append("div", "");
    actions.className = "sie-review-actions";
    icon("discard", t("Discard proposal", "Descartar propuesta"), actions, () => run(async () => {
      await post("review_discard", data);
      renderThread(id, await refresh());
    }));
    if (proposal.stale) return;
    icon("adjust", t("Adjust proposal", "Ajustar propuesta"), actions, () => {
      rail.hidden = true;
      const target = document.getElementById(comment.anchor.section) || article;
      openForm(target, t("Adjust proposal", "Ajustar propuesta"), t("Save proposal", "Guardar propuesta"), async (panel) => {
        const result = await request({kind: "review_proposal", ...data});
        const input = panel.field(t("MyST source", "Contenido MyST"), "content", "textarea");
        input.value = result.content;
        formatMyST(input, {section: comment.anchor.line != null, allowUploads: false});
        panel.save = async (values) => {
          await post("review_adjust", {...data, ...values});
          panel.close();
          thread(id, jump);
        };
      });
    });
    let review;
    if (validated) {
      const label = append("label", "");
      review = document.createElement("input");
      review.type = "checkbox";
      label.append(review, " " + t("Return to functional review", "Volver a revisión funcional"));
    }
    icon("resolve", t("Apply proposal", "Aplicar propuesta"), actions, () => run(async () => {
      const result = await post("review_apply", {...data, review: review?.checked ? "on" : ""});
      if (result.preview_error) renderThread(id, await refresh());
      saved(result, status);
    }));
  }

  async function copyRequest(comment) {
    const url = new URL(location.href);
    url.hash = comment.anchor.section;
    const context = location.origin + "/__editor/mcp · " + comment.id + " · " + url.href;
    const prompt = t("Read the comment with the editor MCP and propose a MyST edit or reply with a question. ",
      "Leé el comentario con el MCP del editor y proponé una edición de MyST o respondé con una pregunta. ") + context;
    try {
      await navigator.clipboard.writeText(prompt);
      status.textContent = t("Request copied.", "Pedido copiado.");
    } catch {
      const input = append("textarea", prompt);
      input.readOnly = true;
      input.setAttribute("aria-label", t("Request for agent", "Pedido para el agente"));
      input.select();
    }
  }

  rail.addEventListener("keydown", (event) => {
    if (event.key === "Escape") close.click();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key.toLowerCase() === "m" && event.altKey && (event.ctrlKey || event.metaKey) && selection && state?.editable) {
      event.preventDefault();
      compose(selection.anchor);
    }
  });
  async function syncComments() {
    if (busy || syncing) {
      refreshQueued = true;
      return;
    }
    if (document.hidden) return;
    refreshQueued = false;
    syncing = true;
    try {
      const result = await refresh();
      const onThread = active && result.comments.find(({id}) => id === active);
      if (!busy && !rail.hidden && onThread &&
          shownThread !== JSON.stringify([onThread, result.editable, result.validated]) &&
          !body.contains(document.activeElement) && !body.querySelector("textarea:not(:read-only)")?.value) {
        renderThread(active, result);
      }
    } catch {
      // User-triggered requests report failures in the comment panel.
    } finally {
      syncing = false;
      if (refreshQueued && !busy) syncComments();
    }
  }
  syncComments();
  window.addEventListener("focus", syncComments);
  if (events) {
    const stream = new EventSource(events);
    stream.onmessage = syncComments;
    body.addEventListener("focusout", (event) => {
      if (!body.contains(event.relatedTarget)) setTimeout(syncComments, 0);
    });
  } else {
    window.setInterval(syncComments, 8000);
  }
}
