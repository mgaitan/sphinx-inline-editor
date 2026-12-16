export function mountGit(editor, {sourcePrefix = "", defaultTitle} = {}) {
  const {config, bar, button, request} = editor;
  const t = (en, es) => config.language?.startsWith("es") ? es : en;
  const shareLabel = t("Share local changes", "Compartir cambios locales");
  const dialog = document.createElement("dialog");
  dialog.className = "sphinx-inline-git";
  dialog.setAttribute("aria-label", shareLabel);
  const title = document.createElement("h2");
  const form = document.createElement("form");
  const fields = document.createElement("div");
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  const actions = document.createElement("div");
  actions.className = "sphinx-inline-actions";
  const close = button(t("Close", "Cerrar"), actions, () => dialog.close());
  const submit = button("", actions, null);
  submit.type = "submit";
  form.append(fields, status, actions);
  dialog.append(title, form);
  document.body.append(dialog);

  let action;
  let busy = false;
  dialog.addEventListener("cancel", (event) => {
    if (busy) event.preventDefault();
  });

  function show(heading, label, operation) {
    if (!dialog.open) dialog.showModal();
    title.textContent = heading;
    fields.replaceChildren();
    status.textContent = "";
    action = operation;
    submit.textContent = label || "";
    submit.hidden = !label;
  }

  async function run(operation) {
    if (busy) return;
    busy = true;
    close.disabled = submit.disabled = fields.inert = true;
    try {
      await operation();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      busy = false;
      close.disabled = submit.disabled = fields.inert = false;
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    if (action) run(() => action(values));
  });

  function shared(url) {
    show(t("Changes shared", "Cambios compartidos"), t("Start another batch", "Empezar otro lote"), async () => {
      const result = await request({action: "start"}, "POST");
      if (result.preview_error) status.textContent = result.preview_error;
      else location.assign("/");
    });
    const link = document.createElement("a");
    link.href = url;
    link.textContent = t("Open the pull request on GitHub", "Abrir el pull request en GitHub");
    link.target = "_blank";
    link.rel = "noopener";
    fields.append(link);
  }

  function field(name, label, kind) {
    const wrapper = document.createElement("label");
    wrapper.append(label);
    const input = document.createElement(kind);
    input.name = name;
    wrapper.append(input);
    fields.append(wrapper);
    return input;
  }

  button(shareLabel, bar, () => {
    show(shareLabel);
    run(async () => {
      const changes = await request({kind: "changes"});
      if (changes.pr) return shared(changes.pr);
      if (!changes.files.length) {
        status.textContent = t("There are no changes to share yet.", "Todavía no hay cambios locales para compartir.");
        return;
      }
      show(shareLabel, t("Open pull request", "Abrir pull request"), async (values) => {
        status.textContent = t("Checking the batch…", "Revisando el lote…");
        const result = await request({action: "share", version: changes.version, ...values}, "POST");
        shared(result.pr);
      });
      const list = document.createElement("ul");
      for (const path of changes.files) {
        const item = document.createElement("li");
        item.textContent = sourcePrefix && path.startsWith(sourcePrefix) ? path.slice(sourcePrefix.length) : path;
        list.append(item);
      }
      fields.append(list);
      const title = field("title", t("Title for GitHub", "Resumen para GitHub"), "input");
      title.maxLength = 150;
      title.required = true;
      title.value = defaultTitle || t("Update documentation", "Actualizar la documentación");
      const issues = field("issues", t("Related issues, if any", "Issues relacionados, si corresponde"), "textarea");
      issues.rows = 2;
      issues.placeholder = "Refs #123";
    });
  });
}
