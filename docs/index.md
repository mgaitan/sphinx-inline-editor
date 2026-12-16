# Sphinx Inline Editor

[![ci](https://github.com/mgaitan/sphinx-inline-editor/workflows/ci/badge.svg)](https://github.com/mgaitan/sphinx-inline-editor/actions?query=workflow%3Aci)
[![docs](https://img.shields.io/badge/docs-blue.svg?style=flat)](https://mgaitan.github.io/sphinx-inline-editor/)
[![Changelog](https://img.shields.io/github/v/release/mgaitan/sphinx-inline-editor?include_prereleases&label=changelog)](https://github.com/mgaitan/sphinx-inline-editor/releases)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/mgaitan/sphinx-inline-editor/actions/workflows/ci.yml)
[![ty](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ty/main/assets/badge/v0.json)](https://github.com/astral-sh/ty)
[![License](https://img.shields.io/badge/license-BSD--3--Clause-blue.svg)](https://github.com/mgaitan/sphinx-inline-editor/blob/main/LICENSE)


Edit MyST pages and sections in a local Sphinx preview.

## Edit a Sphinx project

Install the editor from GitHub in the same Python environment as the project's
Sphinx extensions and theme.

```bash
uv pip install git+https://github.com/mgaitan/sphinx-inline-editor
sphinx-inline-editor docs
```

Open the URL printed by the editor. Use **Edit** next to a page or section title
to open its MyST source in place. **New page** adds a page to the current
document's table of contents.

## Documentation Map (Diataxis)

This project follows the [Diataxis](https://diataxis.fr/) framework:

- Tutorials: learning-oriented, step-by-step.
- How-to guides: goal-oriented operational procedures.
- Reference: factual, lookup-first technical details.
- Explanation: context, rationale, and design choices.


```{toctree}
:maxdepth: 2
:caption: Tutorials

getting_started.md
```

```{toctree}
:maxdepth: 2
:caption: How-to Guides

development_workflow.md
```

```{toctree}
:maxdepth: 2
:caption: Reference

configuration.md
```

```{toctree}
:maxdepth: 2
:caption: Explanation

about_the_docs.md
```

```{toctree}
:maxdepth: 2
:caption: Project Policies

CONTRIBUTING.md
CODE_OF_CONDUCT.md
SECURITY.md
```
