import {addToolbar} from "./toolbar.js";

export function mountEditor(config, options = {}) {
  const article = document.querySelector("main article, article.bd-article") ??
    document.querySelector("[role=main], main, .document .body");
  if (!article) return;

  const language = config.language || "en";
  const es = language.startsWith("es");
  const t = (english, spanish) => es ? spanish : english;
  const stylesheet = Object.assign(document.createElement("link"), {
    rel: "stylesheet", href: new URL("./editor.css", import.meta.url),
  });
  document.head.append(stylesheet);

  let active;
  const leave = (event) => { if (active?.dirty) event.preventDefault(); };
  const bar = document.createElement("div");
  bar.className = "sphinx-inline-bar";
  article.prepend(bar);

  function button(title, parent, action) {
    const node = document.createElement("button");
    node.type = "button";
    node.textContent = title;
    node.onclick = action;
    parent.append(node);
    return node;
  }

  async function request(data, method = "GET") {
    const query = method === "GET" ? "?" + new URLSearchParams(data) : "";
    const options = method === "GET" ? {} : {
      method, headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
    };
    const response = await fetch("/__editor/api" + query, options);
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    return result;
  }

  async function openForm(target, label, submitLabel, load) {
    if (active) {
      active.fields.querySelector("textarea, input, select")?.focus();
      return;
    }
    const opener = document.activeElement;
    const original = document.createDocumentFragment();
    for (const node of [...target.childNodes]) {
      if (node !== bar) original.append(node);
    }
    const form = document.createElement("form");
    form.className = "sphinx-inline-form";
    form.setAttribute("aria-label", label);
    form.innerHTML = '<h2></h2><div class="sphinx-inline-fields"></div><p role="status"></p>' +
      '<div class="sphinx-inline-actions"><button type="button"></button><button type="submit"></button></div>';
    form.querySelector("h2").textContent = label;
    const fields = form.querySelector(".sphinx-inline-fields");
    const feedback = form.querySelector("[role=status]");
    const [cancel, submit] = form.querySelectorAll("button");
    cancel.textContent = t("Cancel", "Cancelar");
    submit.textContent = submitLabel;
    submit.hidden = true;
    feedback.textContent = t("Loading MyST…", "Cargando MyST…");
    target.append(form);
    bar.inert = true;

    const panel = {
      fields, submit, feedback, dirty: false,
      field(title, name, kind, required = true) {
        const wrapper = document.createElement("label");
        wrapper.append(title);
        const input = document.createElement(kind);
        input.name = name;
        input.required = required;
        wrapper.append(input);
        fields.append(wrapper);
        return input;
      },
      close() {
        form.replaceWith(original);
        active = undefined;
        bar.inert = false;
        window.removeEventListener("beforeunload", leave);
        opener?.focus({preventScroll: true});
      },
    };
    active = panel;
    window.addEventListener("beforeunload", leave);
    cancel.onclick = panel.close;
    form.addEventListener("input", (event) => {
      if (event.target.name) panel.dirty = true;
    });
    form.onsubmit = async (event) => {
      event.preventDefault();
      if (!panel.save || submit.disabled) return;
      const values = Object.fromEntries(new FormData(form));
      submit.disabled = cancel.disabled = fields.inert = true;
      feedback.textContent = t("Saving and updating the preview…", "Guardando y actualizando la vista…");
      try {
        if (panel.images) values.images = await panel.images(values.content);
        await panel.save(values);
      } catch (error) {
        feedback.textContent = error.message;
      } finally {
        submit.disabled = cancel.disabled = fields.inert = false;
      }
    };
    try {
      await load(panel);
      if (active !== panel) return;
      feedback.textContent = "";
      submit.hidden = false;
      fields.querySelector("textarea, input, select")?.focus({preventScroll: true});
    } catch (error) {
      feedback.textContent = error.message;
    }
  }

  function saved(result, feedback) {
    if (result.preview_error) {
      feedback.textContent = t("Saved. Sphinx reported a problem.", "Guardado. Sphinx informó un problema.") +
        "\n" + result.preview_error;
      return false;
    }
    if (location.pathname === result.page || (location.pathname === "/" && result.page === "/index.html")) location.reload();
    else location.assign(result.page);
    return true;
  }

  const pageLabel = options.pageLabel?.(config.doc) || t("Edit page", "Editar página");
  const sourceLabel = t("MyST source", "Contenido MyST");
  const sections = JSON.parse(config.sections || "{}");

  function formatMyST(textarea, settings) {
    textarea.spellcheck = false;
    return addToolbar(textarea, {language, ...settings});
  }

  function editPage(doc = config.doc, line, target = article, label = pageLabel) {
    return openForm(target, label, t("Save", "Guardar"), async (panel) => {
      const query = {doc};
      if (line !== undefined) Object.assign(query, {line, revision: config.revision});
      const source = await (options.loadPage || request)(query);
      const textarea = panel.field(sourceLabel, "content", "textarea");
      textarea.value = source.content;
      panel.images = formatMyST(textarea, {section: line !== undefined});
      options.editFields?.(panel, source);
      panel.save = async (values) => {
        const data = {action: "save", doc, revision: source.revision, batch: source.batch, ...values};
        if (line !== undefined) data.line = line;
        const result = await (options.savePage || ((payload) => request(payload, "POST")))(data, source);
        source.revision = result.revision;
        panel.dirty = false;
        if (!saved(result, panel.feedback) && line !== undefined) {
          panel.submit.hidden = true;
          textarea.closest(".sphinx-inline-editor").inert = true;
          button(t("Edit the full page", "Corregir el artículo completo"), panel.fields, () => {
            panel.close();
            editPage(doc);
          });
        }
      };
    });
  }

  function editLink(title, label, action) {
    const row = document.createElement("div");
    row.className = "sphinx-inline-heading";
    title.before(row);
    row.append(title);
    const link = button(t("Edit", "Editar"), row, action);
    link.className = "sphinx-inline-link";
    link.setAttribute("aria-label", label);
  }

  if (config.doc) {
    const title = article.querySelector("h1");
    if (title) editLink(title, pageLabel, () => editPage());
    else button(pageLabel, bar, () => editPage());

    for (const [anchor, line] of Object.entries(sections)) {
      const section = document.getElementById(anchor);
      const heading = section?.querySelector(":scope > :is(h2,h3,h4,h5,h6)");
      if (!heading) continue;
      const name = Array.from(heading.childNodes).filter(n => !n.classList?.contains("headerlink"))
        .map(n => n.textContent).join("").trim();
      const label = t("Edit section", "Editar sección") + " · " + name;
      editLink(heading, label, () => editPage(config.doc, String(line), section, label));
    }
  }

  const editor = {config, sections, article, bar, button, request, saved, openForm, formatMyST, editPage};
  if (options.createPage) {
    options.createPage(editor);
  } else {
    const newLabel = t("New page", "Nueva página");
    button(newLabel, bar, () => openForm(article, newLabel, t("Create", "Crear"), async (panel) => {
      const source = await request({doc: config.doc});
      panel.field(t("Title", "Título"), "title", "input");
      panel.images = formatMyST(panel.field(sourceLabel, "content", "textarea"), {newPage: true});
      panel.save = async (values) => {
        const result = await request({action: "create", doc: config.doc, revision: source.revision, batch: source.batch, ...values}, "POST");
        panel.dirty = false;
        if (!saved(result, panel.feedback)) {
          panel.submit.hidden = true;
          if (result.page) {
            button(t("Edit the saved page", "Editar la página guardada"), panel.fields, () => {
              panel.close();
              editPage(result.doc);
            });
          }
        }
      };
    }));
  }
  return editor;
}
