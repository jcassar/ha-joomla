<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
# Devices and entities

**One device per site**, named after the site (its Global Configuration name, or its address), with a link to its
administrator:

| Entity | What |
|---|---|
| Published, Unpublished, Featured articles | Counts (Archived and Trashed articles are there too, disabled) |
| Latest article | The newest published article's title; its ID, alias, hits and whether it is featured as attributes |
| Latest article published | When it was published |
| Users | How many accounts |
| New users (24 h), Visitors signed in (24 h) | Registered, and signed in, over the last 24 hours |
| Users awaiting activation | Registered, but not activated yet (Blocked users is there too, disabled) |
| Joomla version (diagnostic) | From the core's own extension record |
| Site offline | Joomla's maintenance mode, as a switch: on takes the site offline |
| API | On while the site's API answers; always available, so it can tell you when the site is down |
| Debug mode | On when Joomla's debug mode is on (a problem on a live site) |
| Sign-ins, Content, Users, Contact form, System | Event entities, fed by the plugin: see [events](events.md) |

The numbers are read every 5 minutes, and again right after the plugin reports a change.

**Only what the token may read.** Each part (articles, users, Global Configuration, extensions) is read on its
own. A part the token's user may not read, or whose Web Services plugin is off, gets no entities. A Manager's
token, for example, reads the articles and users but not Global Configuration: no Site offline switch or Debug
mode.

**When the site is down,** the counts become unavailable and **API** turns off; they come back by themselves.

**Download diagnostics** on the integration gives the settings (without the token or the webhook), what could be
read, and the counts.

[← Back to the README](../README.md)
