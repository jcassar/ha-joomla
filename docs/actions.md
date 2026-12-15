<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
# Actions

| Action | What Joomla does |
|---|---|
| `joomla.create_article` | Writes an article: `title`, `text` (HTML), and optionally `category_id` (2, Uncategorised, by default), `state`, `featured`, `language`, `alias`, `note`. Returns `article_id` and `alias`. |
| `joomla.set_article_state` | Sets an article (`article_id`) to `published`, `unpublished`, `archived` or `trashed`. |
| **Site offline** switch | `switch.turn_on` takes the site offline (Joomla's maintenance mode), `switch.turn_off` brings it back. Needs a Super User's token. |

Both actions take `config_entry_id` when more than one site is set up. Joomla checks the token's user's
permissions in the article's category: the user needs **Create** to write and **Edit State** to change the state.

## Examples

A notice on the site when the generator starts:

```yaml
actions:
  - action: joomla.create_article
    data:
      title: "Power outage"
      text: "<p>The generator started at {{ now().strftime('%H:%M') }}.</p>"
      featured: true
    response_variable: article
  - action: notify.mobile_app_phone
    data:
      message: "Posted article {{ article.article_id }}"
```

The site offline during the nightly backup:

```yaml
triggers:
  - trigger: time
    at: "02:00:00"
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.my_site_site_offline
  - action: shell_command.backup_site
  - action: switch.turn_off
    target:
      entity_id: switch.my_site_site_offline
```

[← Back to the README](../README.md)
