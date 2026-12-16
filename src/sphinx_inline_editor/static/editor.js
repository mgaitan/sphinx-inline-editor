(() => {
  const config = document.currentScript.dataset;
  if (config.doc) import("./editor-ui.js").then(({mountEditor}) => mountEditor(config));
})();
