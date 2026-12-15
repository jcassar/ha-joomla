<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
# Development

| Folder | What |
|---|---|
| `custom_components/joomla/` | The Home Assistant integration |
| `joomla/plg_system_homeassistant/` | The Joomla plugin (System - Home Assistant) |
| `tools/build_plugin.py` | Builds the plugin's installable zip into `dist/` |
| `tools/gen_logo.py` | Draws the logo: the integration's icon (`brand/`) and the README banner (`images/`) |
| `tests/` | The integration's tests; `tests/e2e/` runs both sides against a real Joomla |
| `tests/frontend/demo.html` | The Joomla card alone, with a stand-in Home Assistant: `python -m http.server 8790`, then open `/tests/frontend/demo.html` |

```bash
python -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest --cov
```

The tests use `pytest-homeassistant-custom-component` against a fake Joomla API (Home Assistant's test harness
does not run on Windows). GitHub Actions runs on every push:

- **Tests:** pytest on the oldest and newest Home Assistant supported, coverage 95% or more; a PHP lint of the
  plugin, its manifest and language files, and the zip build.
- **Validate:** `hassfest`.
- **Joomla end-to-end:** installs a real Joomla 6.2.2 on Apache and MySQL, installs the plugin from its zip, and
  checks the client's readings and changes, maintenance mode, and the plugin's events against it.

Change the plugin's version in both `homeassistant.xml` and `HomeAssistant::VERSION`; `tools/build_plugin.py`
refuses to build when they differ.

Every file that can hold a comment starts with the copyright line and `SPDX-License-Identifier:
GPL-3.0-or-later`.

[← Back to the README](../README.md)
