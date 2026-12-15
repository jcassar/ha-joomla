<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
# Security

**Home Assistant → Joomla**

- The token is sent only in Joomla's `X-Joomla-Token` header. Home Assistant keeps it in its configuration
  storage, and diagnostics leave it out. Use `https://` for the site if the LAN between the two is not trusted.
- Joomla checks the token's user's permissions on every request. Give the `homeassistant` user only what you want
  Home Assistant to do: a **Manager** reads and writes articles; only a **Super User** may change Global
  Configuration (the Site offline switch).
- Redirects are not followed, so the token is never sent to another address.
- To cut Home Assistant off, disable the token on the user (**Edit Account → Joomla API Token**), or block the user.

**Joomla → Home Assistant**

- The plugin sends only to a Home Assistant webhook address (`http(s)://host/api/webhook/...`); it refuses any
  other address.
- The webhook takes calls from the local network only, and the integration checks each event: its size (64 KiB at
  most), that it is JSON, and that its type is one it knows. Texts are cut to 1000 characters.
- The webhook's ID is the secret: diagnostics leave it out. Remove and re-add the integration for a new one.
- The plugin never sends passwords. A failed sign-in carries the name that was typed and the visitor's address.
  The contact form's text is sent only if **Include the message** is on.

[← Back to the README](../README.md)
