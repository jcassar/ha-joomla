<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jcassar/ha-joomla/main/images/logo_wordmark_dark.png">
  <img alt="Joomla for Home Assistant" src="https://raw.githubusercontent.com/jcassar/ha-joomla/main/images/logo_wordmark.png">
</picture>

# Joomla for Home Assistant

A Joomla site in Home Assistant, both ways:

- **Home Assistant reads and drives the site** through Joomla's own Web Services API: article and user counts, the
  newest article, Joomla's version, maintenance mode as a switch, and actions to write, publish or trash articles.
- **The site tells Home Assistant what happens**, the moment it happens: a small Joomla plugin sends sign-ins,
  failed sign-ins, new and changed articles, registrations, contact form messages, Joomla and extension updates and
  configuration changes to the integration's webhook.

Written for Joomla 6.2 (it uses only what Joomla 4 and later offer) and Home Assistant 2026.2 or newer. Everything
stays on the LAN: Home Assistant calls the site's address, and the site calls Home Assistant's.

| Folder | What |
| --- | --- |
| `custom_components/joomla/` | the Home Assistant integration |
| `joomla/plg_system_homeassistant/` | the Joomla plugin (System - Home Assistant) |
| `tools/build_plugin.py` | builds the plugin's installable zip into `dist/` |
| `tools/gen_logo.py` | draws the logo: the integration's icon (`brand/`) and the README banner (`images/`) |
| `tests/` | the integration's tests; `tests/e2e/` runs both sides against a real Joomla in GitHub Actions |

## 1. Joomla: a user and a token for Home Assistant

1. **Users > Manage > New**: a user named `homeassistant`, in the **Super Users** group. A Super User is needed for
   the maintenance switch (it changes Global Configuration); a Manager is enough for articles and counts, and the
   integration leaves out what the token may not read.
2. **System > Plugins**: check that **API Authentication - Web Services Joomla Token**, **User - Joomla API Token**
   and the **Web Services - Content**, **Users**, **Config**, **Installer** and **Contact** plugins are enabled (they
   are on a new Joomla).
3. Sign in to the administrator **as that user**, open **Edit Account > Joomla API Token**, and copy the token. (Joomla
   shows a token only to its own user, even to a Super User.)

## 2. Home Assistant: the integration

1. Install it with [HACS](https://hacs.xyz): **HACS > ⋮ > Custom repositories**, add
   `https://github.com/jcassar/ha-joomla` as an **Integration**, then download **Joomla** and restart Home Assistant.
   (Or copy `custom_components/joomla` into Home Assistant's `config/custom_components/` folder and restart.)
2. **Settings > Devices & services > Add integration > Joomla**: the site's address (for example
   `http://192.168.1.10`, the address of its home page) and the token. Turn off **Verify the certificate** only for an
   `https://` site with a self-signed certificate.
3. The last screen shows the site's **webhook address**, for example `http://192.168.1.20:8123/api/webhook/0f3c...`.
   Copy it for the plugin. It is shown again under the site's **Reconfigure**.

## 3. Joomla: the plugin

1. Build the zip: `python tools/build_plugin.py` (it writes `dist/plg_system_homeassistant-1.0.0.zip`).
2. **System > Install > Extensions > Upload Package File**: the zip.
3. **System > Plugins > System - Home Assistant**: paste the webhook address, choose the events, set **Status** to
   **Enabled**, and **Save**. Saving sends a test event, and Joomla says whether Home Assistant received it.

The webhook only accepts calls from Home Assistant's own network (the site is on the LAN). Home Assistant's
answer to anything else is an empty 200, so the plugin checks the integration's own `{"ok": true}` before it says the
test worked. A failed send never slows or breaks the site: it writes a line to Joomla's `homeassistant.php` log.

## What you get

All on one device, named after the site.

| Entity | What |
| --- | --- |
| Published, Unpublished, Featured articles | counts (Archived and Trashed are there, disabled) |
| Latest article | the newest published article's title; its ID, alias and hits as attributes |
| Latest article published | when it was published |
| Users, New users (24 h), Visitors signed in (24 h), Users awaiting activation | counts (Blocked users is there, disabled) |
| Joomla version | from the core's own extension record |
| Site offline | Joomla's maintenance mode: on takes the site offline |
| API | on while the site's API answers |
| Debug mode | on when Joomla's debug mode is on (a problem on a live site) |
| Sign-ins, Content, Users, Contact form, System | event entities, fed by the plugin |

The numbers are read every 5 minutes, and again right after the plugin reports a change.

### Events

Each plugin event updates its event entity (the event's details are its attributes) and is fired on Home
Assistant's bus as `joomla_event`, with `type`, `entry_id`, `site`, `time` and the details.

| Event entity | Event types | Details |
| --- | --- | --- |
| Sign-ins | `login`, `login_failed`, `logout` (off by default) | `username`, `client` (site or administrator), `ip`; `reason` for a failure |
| Content | `article_added`, `article_updated`, `article_published`, `article_unpublished`, `article_archived`, `article_trashed`, `article_deleted` | `article_id`, `title`, `by` (who), `client` |
| Users | `user_registered` (a visitor signed up), `user_added` (an administrator), `user_deleted` | `user_id`, `username`, `name`, `needs_activation` |
| Contact form | `contact_submitted` | `contact`, `from_name`, `from_email`, `subject`, `message` (can be turned off) |
| System | `joomla_updated`, `extension_installed`, `extension_updated`, `extension_uninstalled`, `config_saved`, `test` | versions, extension name and type, `offline`, `debug` |

Sign-ins through the API, Home Assistant's own among them, are never sent.

### Actions

- **`joomla.create_article`**: `title`, `text` (HTML), and optionally `category_id` (2, Uncategorised, by default),
  `state`, `featured`, `language`, `alias`, `note`. Returns `article_id`.
- **`joomla.set_article_state`**: `article_id` and `state` (published, unpublished, archived or trashed).

Both take `config_entry_id` when more than one site is set up. Joomla checks the token's user's permissions in the
article's category.

### Examples

A failed administrator sign-in on the phone:

```yaml
triggers:
  - trigger: event
    event_type: joomla_event
    event_data:
      type: login_failed
      client: administrator
actions:
  - action: notify.mobile_app_phone
    data:
      title: "Joomla: failed sign-in"
      message: "{{ trigger.event.data.username }} from {{ trigger.event.data.ip }}"
```

A notice on the site when the generator starts, and the site offline during the nightly backup:

```yaml
actions:
  - action: joomla.create_article
    data:
      title: "Power outage"
      text: "<p>The generator started at {{ now().strftime('%H:%M') }}.</p>"
      featured: true
```

```yaml
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.my_site_site_offline
```

## Development

The integration's tests run in GitHub Actions (Home Assistant's test harness does not run on Windows):
`pytest` against a fake Joomla API, `hassfest`, a PHP lint of the plugin, and an end-to-end run that installs a real
Joomla 6.2.2 on MySQL, installs the plugin from its zip, and checks the client's readings and changes and every
plugin event against it (`tests/e2e/`).

Change the plugin's version in both `homeassistant.xml` and `HomeAssistant::VERSION`; `tools/build_plugin.py`
refuses to build when they differ.

## License

GNU General Public License, version 3 or (at your option) any later version. See [LICENSE](LICENSE).

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
version. It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied
warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
