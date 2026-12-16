<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
# Actions

| Action | What Joomla does |
|---|---|
| `joomla.create_article` | Writes an article: `title`, `text` (HTML), and optionally `category_id` (2, Uncategorised, by default), `state`, `featured`, `language`, `access` (`public`, `registered`, `special`, `guest`, `super_users`, or a viewing access level's ID), `alias`, `note`, and `image` (the intro picture blog and category lists show: a site path such as `images/x.jpg` or a full URL) with `image_alt`. A picture given by full URL is copied to the site (`copy_image`, on by default) under `images/<image_folder>` (`articles` by default), named after the alias or title, and the article, its text included, uses that copy, so visitors need not reach where it came from; this needs the **Web Services - Media** plugin enabled and the token's user allowed in Media. Returns `article_id`, `alias` and `image` (the picture's site path). |
| `joomla.set_article_state` | Sets an article (`article_id`) to `published`, `unpublished`, `archived` or `trashed`. |
| `joomla.get_article` | Reads an article (`article_id`) and returns it: `title`, `alias`, `text` (the intro and full text, HTML), `state`, `featured`, `category_id`, `category`, `language`, `created`, `publish_up`, `modified`, `image` (`image_intro`, `image_full`, as full URLs) and `link`. Changes nothing. |
| `joomla.get_articles` | Lists articles, newest first (`category_id`, `state`, `search`, `limit` up to 500; published and unpublished when no `state`), and returns `articles`: each one's `article_id`, `title`, `alias`, `note`, `state`, `featured`, `access`, `category_id`, `language`, `created`, `modified`, `publish_up` and `link`. No text: `get_article` reads one whole. Changes nothing. |
| `joomla.update_article` | Changes an article (`article_id`): only the fields given (`title`, `text`, `category_id`, `state`, `featured`, `access`, `alias`, `note`, `image`, `image_alt`), the others stay. A picture by full URL is copied to the site as with `create_article`; the same picture as the article's own keeps its file, a new one gets a file of its own. Returns `article_id`, `alias` and `image`. |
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

A [Tandoor Recipes](https://github.com/jcassar/ha-tandoor) recipe published as an article, with its picture
(ha-tandoor's `tandoor.get_recipe` writes the article's HTML;
[the full script](https://github.com/jcassar/ha-tandoor/blob/main/docs/joomla.md)):

```yaml
actions:
  - action: tandoor.get_recipe
    data:
      name: "Algerian Couscous"
    response_variable: found
  - action: joomla.create_article
    data:
      title: "{{ found.name }}"
      text: "{{ found.html }}"
      category_id: 8
      state: unpublished
      image: "{{ found.image_url or '' }}"
      image_folder: recipes
      access: registered
      alias: "{{ found.name | slugify | replace('_', '-') }}"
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
