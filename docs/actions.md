<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
# Actions

| Action | What Joomla does |
|---|---|
| `joomla.create_article` | Writes an article: `title`, `text` (HTML), and optionally `category_id` (2, Uncategorised, by default), `state`, `featured`, `language`, `alias`, `note`. Returns `article_id` and `alias`. |
| `joomla.set_article_state` | Sets an article (`article_id`) to `published`, `unpublished`, `archived` or `trashed`. |
| `joomla.get_article` | Reads an article (`article_id`) and returns it: `title`, `alias`, `text` (the intro and full text, HTML), `state`, `featured`, `category_id`, `category`, `language`, `created`, `publish_up`, `modified`, `image` (`image_intro`, `image_full`, as full URLs) and `link`. Changes nothing. |
| **Site offline** switch | `switch.turn_on` takes the site offline (Joomla's maintenance mode), `switch.turn_off` brings it back. Needs a Super User's token. |

The actions take `config_entry_id` when more than one site is set up. Joomla checks the token's user's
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

An article sent to [Tandoor Recipes](https://github.com/jcassar/ha-tandoor) as a recipe (Tandoor reads the list under
its Ingredients heading and the steps under Directions):

```yaml
actions:
  - action: joomla.get_article
    data:
      article_id: 12
    response_variable: article
  - action: tandoor.import_recipe
    data:
      name: "{{ article.title }}"
      html: "{{ article.text }}"
      image_url: "{{ article.image or '' }}"
      source_url: "{{ article.link }}"
      keywords: [Joomla]
    response_variable: recipe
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
