<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
# Troubleshooting

**Adding the site in Home Assistant**

| Seen | Cause and fix |
|---|---|
| "Cannot reach Joomla's API at this address" | Wrong address (use the home page's, without `/administrator`), the site is down, or its API is off: the **Web Services** plugins must be enabled. Try `http://SITE/api/index.php/v1/content/articles` in a browser: Joomla should answer with a JSON error, not a page. |
| "The API token was refused" | The token was mistyped, or disabled: check **API Authentication - Web Services Joomla Token** and **User - Joomla API Token** are enabled, and the token is enabled on the user. |
| "The site's certificate was refused" | A self-signed certificate: turn off **Verify the certificate**. |
| "The token works, but its user may not read..." | Give the user more rights (Manager or Super User), or enable the **Web Services - Content**, **Users** and **Config** plugins. |
| An entity is missing | The token's user may not read that part: see [entities](entities.md). |
| "Only a Super User's token may take the site offline" | The Site offline switch changes Global Configuration: use a Super User's token. |

**The plugin**

| Seen when saving it | Cause and fix |
|---|---|
| "Home Assistant cannot be reached" | Wrong address or port, or Home Assistant is down. The address must be Home Assistant's LAN address. |
| "Home Assistant did not take it: check the webhook address" | Home Assistant answered, but not the integration: the webhook ID is wrong, or the call came from outside the local network. Copy the address again from **Reconfigure**. |
| "HTTP 503: the Joomla integration is not loaded" | The site is set up in Home Assistant but failed to load: see its status under Settings → Devices & services. |

Later failures go to Joomla's log, `administrator/logs/homeassistant.php`, one line per event not sent.

[← Back to the README](../README.md)
