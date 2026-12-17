<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/jcassar/ha-joomla/main/images/logo_wordmark_dark.png">
  <img alt="Joomla for Home Assistant" src="https://raw.githubusercontent.com/jcassar/ha-joomla/main/images/logo_wordmark.png">
</picture>

# Your Joomla site, right where you already look 🌐

Your Joomla site becomes a Home Assistant device. Someone fails to sign in, a visitor registers, a contact form
comes in, and your dashboards, automations and phone know about it within seconds. Take the site offline, or post
an article, from Home Assistant.

Set up in a few minutes. No YAML.

[![Latest release](https://img.shields.io/github/release/jcassar/ha-joomla.svg)](https://github.com/jcassar/ha-joomla/releases)
[![Validate](https://github.com/jcassar/ha-joomla/actions/workflows/validate.yaml/badge.svg)](https://github.com/jcassar/ha-joomla/actions/workflows/validate.yaml)
[![Tests](https://github.com/jcassar/ha-joomla/actions/workflows/tests.yaml/badge.svg)](https://github.com/jcassar/ha-joomla/actions/workflows/tests.yaml)
[![Joomla end-to-end](https://github.com/jcassar/ha-joomla/actions/workflows/joomla-e2e.yaml/badge.svg)](https://github.com/jcassar/ha-joomla/actions/workflows/joomla-e2e.yaml)
[![Home Assistant 2026.2 or newer](https://img.shields.io/badge/Home%20Assistant-2026.2%2B-41bdf5.svg)](https://github.com/jcassar/ha-joomla/blob/main/docs/installation.md)
[![Joomla 6.2](https://img.shields.io/badge/Joomla-6.2-5091cd.svg)](https://github.com/jcassar/ha-joomla/blob/main/docs/installation.md)
[![License: GPL v3](https://img.shields.io/badge/license-GPL%20v3-blue.svg)](https://github.com/jcassar/ha-joomla/blob/main/LICENSE)

## Sound familiar?

- Someone tried fifty passwords on the administrator last night. You found out from the log a week later.
- A visitor registered and has been waiting three days for you to activate the account.
- The contact form sends its messages to a mailbox nobody reads.
- To see what the site is up to, you open the administrator, sign in again, and click around.

Joomla already knows. This brings what it knows into Home Assistant.

## What you get

**🌐 The site is a device.** Published, unpublished and featured articles, the newest article and when it went
out, how many users, how many registered or signed in today, how many wait for activation, and Joomla's version.
An **API** sensor says when the site stops answering, and a **Debug mode** sensor when debug is left on.
[Devices and entities](https://github.com/jcassar/ha-joomla/blob/main/docs/entities.md)

**🔔 The site tells you, the moment it happens.** A small Joomla plugin sends what happens on the site to Home
Assistant: sign-ins and failed sign-ins, articles added, changed, published or trashed, new users, contact form
messages, Joomla and extension updates, and Global Configuration saves. Each one updates an event entity and fires
a `joomla_event` for your automations.
[Events](https://github.com/jcassar/ha-joomla/blob/main/docs/events.md)

**🛠️ Drive the site from Home Assistant.** A **Site offline** switch puts Joomla in maintenance mode, for the
nightly backup or an update. Post an article when the generator starts, or unpublish one at a set time. From a
dashboard button, a script or an automation.
[Actions](https://github.com/jcassar/ha-joomla/blob/main/docs/actions.md)

**📰 Your site, inside a dashboard.** The **Joomla site** card shows the site as a visitor sees it: its logo,
colours and menu, the articles as a blog (or a carousel, where the site has one), and each article's page. New articles appear within seconds.
[Dashboard](https://github.com/jcassar/ha-joomla/blob/main/docs/dashboard.md)

**🔒 It goes through the front door.** Home Assistant reads the site through Joomla's own Web Services API, with
its own user's API token, and Joomla checks that user's permissions on every request. The plugin only calls Home
Assistant's webhook, which takes calls from your LAN only.
[Security](https://github.com/jcassar/ha-joomla/blob/main/docs/security.md)

## Safe to try

- **Free and open source.** GPL v3, no account, nothing leaves your network.
- **Look before you touch.** Give its user the **Manager** group and it reads articles and users; only a **Super
  User** may take the site offline. What the token may not read simply does not show up.
- **It never gets in the site's way.** The plugin sends its events after the page is done; if Home Assistant is
  down, the site carries on and the plugin writes a line to its log.
- **Easy to remove.** Delete the integration and its device and entities go with it. Disable the plugin, or the
  token on the Joomla user, and the two stop talking.

> **This is not part of the Home Assistant or Joomla projects.** It is a community project, not made, endorsed or
> supported by either, and it comes as-is, without warranty. Joomla! is a trademark of Open Source Matters, Inc.

## Get it

You need Home Assistant 2026.2 or newer, and a Joomla site on your LAN (built and tested on Joomla 6.2).

[![Open this repository in the Marketplace of your Home Assistant.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jcassar&repository=ha-joomla&category=integration)

1. **In Joomla**, make a `homeassistant` user (Super User for the maintenance switch, Manager otherwise), sign in
   as that user, and copy the token from **Edit Account → Joomla API Token**.
2. **Install** Joomla from the Marketplace of your Home Assistant (or HACS → ⋮ → Custom repositories →
   `https://github.com/jcassar/ha-joomla`, Integration), and restart Home Assistant.
3. **Add the integration**: Settings → Devices & services → Add integration → **Joomla**. Enter the site's address
   (for example `http://192.168.1.10`) and the token. The last screen shows the **webhook address**: copy it.
4. **In Joomla**, install the plugin zip from the [latest release](https://github.com/jcassar/ha-joomla/releases/latest) (System → Install → Extensions), open **System - Home Assistant**, paste
   the webhook address, enable it and save. Joomla says "Home Assistant received the test event."

Done. Your site is in Settings → Devices & services → Joomla.
[Installation and setup, step by step](https://github.com/jcassar/ha-joomla/blob/main/docs/installation.md)

## More

- **Something not working?** The [troubleshooting page](https://github.com/jcassar/ha-joomla/blob/main/docs/troubleshooting.md)
  covers the usual suspects; for the rest, [open an issue](https://github.com/jcassar/ha-joomla/issues).
- **Documentation:** [entities](https://github.com/jcassar/ha-joomla/blob/main/docs/entities.md),
  [dashboard](https://github.com/jcassar/ha-joomla/blob/main/docs/dashboard.md),
  [events](https://github.com/jcassar/ha-joomla/blob/main/docs/events.md),
  [actions](https://github.com/jcassar/ha-joomla/blob/main/docs/actions.md),
  [installation](https://github.com/jcassar/ha-joomla/blob/main/docs/installation.md),
  [security](https://github.com/jcassar/ha-joomla/blob/main/docs/security.md).
- **The Joomla side:** the plugin, in
  [`joomla/plg_system_homeassistant/`](https://github.com/jcassar/ha-joomla/tree/main/joomla/plg_system_homeassistant).
- **Contributing:** start with the [development guide](https://github.com/jcassar/ha-joomla/blob/main/docs/development.md).
- **License:** [GPL v3 or later](https://github.com/jcassar/ha-joomla/blob/main/LICENSE). Copyright (c) 2026
  Cassar & Son Industries L.L.C.
