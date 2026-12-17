<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
# The Joomla card: your site in a dashboard

The integration brings its own card, **Joomla site** (`custom:joomla-card`): the site as a visitor sees it, inside
Home Assistant, with its own look. Like Joomla's Cassiopeia template, it has:

- **The template's layout:** the left sidebar, the content and the right sidebar side by side (stacked on a
  narrow card, content first), with the top and bottom positions across, as Cassiopeia places them.
- **The site's modules, in their positions:** on the pages they are assigned to, for the card's access level.
  Custom modules show their text; menu modules their menu; Latest and Most Read articles their lists; the Login
  Form a link to sign in on the site (signing in cannot happen inside Home Assistant); other modules their title
  and a link to the site. The breadcrumbs, search box and the footer's own line are not repeated.
- **The site's header:** its logo, its tagline and its colours, read from the site's home page.
- **The site's menu:** its main menu's items (the menu holding the home page), in its order: Featured Articles
  (of the categories the item names; with none featured, nothing, as on the site, whose modules fill the page;
  the category of the same name when the modules cannot be read), a
  category blog or list, an article; other items open on the site. When the
  token may not read the menus, Home and one entry per category instead. Plus a search box.
- **The articles as a blog:** Home shows the featured articles (all of them when none is featured), a category its
  own. Each article shows its intro picture, its details (author, category, date, hits), its intro text and **Read
  more**.
- **A carousel:** a menu item of the **Category Carousel** type (the template layout in
  [ha-tandoor's Joomla guide](https://github.com/jcassar/ha-tandoor/blob/main/docs/joomla.md#a-recipes-menu-with-a-carousel))
  shows its category as on the site: one slide per article, with its intro picture, its title and the start of its
  text, as many, in the order and for as long as the menu item sets. The slides turn by themselves (they pause under
  the mouse) until you tap previous, next, a dot or an article, or use the arrow keys.
- **An article's page:** tap a title for its full text and picture, with a link to open it on the site.
- **The site's footer.**

Nothing to install for it: the integration loads the card in every dashboard. It reads the site when it opens, and
again as soon as the site's **Content** event entity changes (an article added, changed, published or trashed), so
a new article shows up within seconds when the [plugin](installation.md#3-joomla-the-plugin) is installed.

## Add it

Edit a dashboard → **Add card** → search for **Joomla site**. Its editor sets which articles it shows, how many
before **More articles**, whether the header shows and, with several Joomla sites, which one. Or paste:

```yaml
type: custom:joomla-card
# access: registered   # which articles: registered (default: Public and Registered, as a signed-in member sees
#                      # them), public (as a visitor who is not signed in) or all
# per_page: 10         # articles before "More articles"
# header: true         # false: the articles only, without the logo, tagline and menu
# site: Cassar Family Intranet   # with several Joomla sites: the entry's title (or ID); the first one otherwise
```

In a **sections** view, give it the full width (`grid_options: {columns: full}`), or put it alone in a **Panel**
view for the whole page.

### Opening it on an article from elsewhere

The card follows the page's address: `?joomla_article=12` opens article 12, `?joomla_category=8` category 8. For
example, a button whose `tap_action` is `{action: navigate, navigation_path: "?joomla_article=12"}`.

## What it shows, and what it does not

- **The articles on the site now:** published, not scheduled for later, not expired, in a published category; the
  newest 50. Which access levels it shows is the card's `access` setting: Joomla's API gives Home Assistant every
  article its token's user may read, so the card does the sorting a visitor's sign-in would.
- **What it leaves out, it says:** the footer counts the published articles not shown, and why (scheduled for
  later, expired, in an unpublished category, or another access level than the card's).
- **The articles' text is cleaned:** text, formatting, headings, lists, tables, quotes, links and pictures are kept,
  and so are layout styles (grid and flex columns, sizes, spacing, alignment, colours); scripts, frames, forms,
  event attributes and any style that loads or places something (`url()`, `position`) are dropped, and links open in a new tab. Content plugins'
  tags (`{loadmodule ...}`) show as text.
- **The pictures come from the site itself**, so the browser showing the dashboard must reach the site: on the LAN,
  yes; through Home Assistant Cloud or another remote address, only if the site is reachable there too (and over
  `https` when Home Assistant is).

The card reads the site with the integration's token, so nothing new is needed in Joomla. The home page, for its
look, is read without the token, as any visitor's browser reads it.

[← Back to the README](../README.md)
