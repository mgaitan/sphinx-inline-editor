(() => {
  const config = document.currentScript.dataset;
  if (!config.doc) return;
  const article = document.querySelector("main article, article.bd-article") ??
    document.querySelector("[role=main], main, .document .body");
  if (!article) return;

  const es = config.language.startsWith("es");
  const t = (english, spanish) => es ? spanish : english;
  const stylesheet = Object.assign(document.createElement("link"), {
    rel: "stylesheet", href: "/__editor/editor.css",
  });
  document.head.append(stylesheet);

  let active;
  const leave = (event) => { if (active?.dirty) event.preventDefault(); };
  const bar = document.createElement("div");
  bar.className = "sphinx-inline-bar";
  article.prepend(bar);

  function button(parent, title, action) {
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
      active.fields.querySelector("textarea, input")?.focus();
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
      field(name, title, kind) {
        const wrapper = document.createElement("label");
        wrapper.append(title);
        const input = document.createElement(kind);
        input.name = name;
        input.required = true;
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
        const images = await panel.images(values.content);
        await panel.save({...values, images});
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
      fields.querySelector("textarea, input")?.focus({preventScroll: true});
    } catch (error) {
      feedback.textContent = error.message;
    }
  }

  function showSaved(panel, result) {
    panel.dirty = false;
    if (result.preview_error) {
      panel.feedback.textContent = t("Saved. Sphinx reported a problem.", "Guardado. Sphinx informó un problema.") +
        "\n" + result.preview_error;
      return false;
    }
    if (location.pathname === result.page) location.reload();
    else location.assign(result.page);
    return true;
  }

  const pageLabel = t("Edit page", "Editar página");
  const sourceLabel = t("MyST source", "Contenido MyST");

  const toolbar = import("./toolbar.js");

  function edit(doc, target, label, line) {
    return openForm(target, label, t("Save", "Guardar"), async (panel) => {
      const query = {doc};
      if (line !== undefined) Object.assign(query, {line, revision: config.revision});
      const source = await request(query);
      const textarea = panel.field("content", sourceLabel, "textarea");
      textarea.value = source.content;
      const {addToolbar} = await toolbar;
      panel.images = addToolbar(textarea, {language: config.language, section: line !== undefined});
      panel.save = async ({content, images}) => {
        const data = {action: "save", doc, revision: source.revision, content, images};
        if (line !== undefined) data.line = line;
        const result = await request(data, "POST");
        source.revision = result.revision;
        showSaved(panel, result);
      };
    });
  }

  function editLink(title, label, action) {
    const row = document.createElement("div");
    row.className = "sphinx-inline-heading";
    title.before(row);
    row.append(title);
    const link = button(row, t("Edit", "Editar"), action);
    link.className = "sphinx-inline-link";
    link.setAttribute("aria-label", label);
  }

  const title = article.querySelector("h1");
  const editPage = () => edit(config.doc, article, pageLabel);
  if (title) editLink(title, pageLabel, editPage);
  else button(bar, pageLabel, editPage);

  for (const [anchor, line] of Object.entries(JSON.parse(config.sections))) {
    const section = document.getElementById(anchor);
    const heading = section?.querySelector(":scope > :is(h2,h3,h4,h5,h6)");
    if (!heading) continue;
    const name = Array.from(heading.childNodes).filter(n => !n.classList?.contains("headerlink"))
      .map(n => n.textContent).join("").trim();
    const label = t("Edit section", "Editar sección") + " · " + name;
    editLink(heading, label, () => edit(config.doc, section, label, String(line)));
  }

  const newLabel = t("New page", "Nueva página");
  button(bar, newLabel, () => openForm(article, newLabel, t("Create", "Crear"), async (panel) => {
    const source = await request({doc: config.doc});
    panel.field("title", t("Title", "Título"), "input");
    const {addToolbar} = await toolbar;
    panel.images = addToolbar(panel.field("content", sourceLabel, "textarea"), {
      language: config.language, newPage: true,
    });
    panel.save = async (values) => {
      const result = await request({action: "create", doc: config.doc, revision: source.revision, ...values}, "POST");
      if (!showSaved(panel, result)) {
        panel.submit.hidden = true;
        if (result.page) {
          button(panel.fields, t("Edit the saved page", "Editar la página guardada"), () => {
            panel.close();
            edit(result.doc, article, pageLabel);
          });
        }
      }
    };
  }));
})();
