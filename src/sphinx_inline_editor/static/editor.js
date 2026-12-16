(async () => {
  const config = document.currentScript.dataset;
  const {mountEditor} = await import("./editor-ui.js");
  const editor = mountEditor(config, config.doc ? {} : {createPage() {}});
  if (!editor) return;
  const options = await editor.request({kind: "editor"});
  if (config.doc) {
    const {mountReview} = await import("./review.js");
    mountReview(editor, options);
  }
  if (options.git) {
    const {mountGit} = await import("./git.js");
    mountGit(editor);
  }
})();
