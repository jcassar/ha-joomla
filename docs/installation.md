<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
# Installation and setup

Built and tested on Joomla 6.2 and Home Assistant 2026.2 or newer. Everything stays on the LAN: Home Assistant
calls the site's address, and the site calls Home Assistant's.

## 1. Joomla: a user and a token for Home Assistant

1. **Users → Manage → New**: a user named `homeassistant`, in the **Super Users** group. A Super User is needed
   for the maintenance switch (it changes Global Configuration); a **Manager** is enough for articles and counts,
   and the integration leaves out what the token may not read.
2. **System → Plugins**: check that **API Authentication - Web Services Joomla Token**, **User - Joomla API
   Token** and the **Web Services - Content**, **Users**, **Config**, **Installer** and **Contact** plugins are
   enabled (they are on a new Joomla).
3. Sign in to the administrator **as that user**, open **Edit Account → Joomla API Token**, and copy the token.
   (Joomla shows a token only to its own user, even to a Super User.)

## 2. Home Assistant: the integration

1. Install it from the Marketplace of your Home Assistant, or with [HACS](https://hacs.xyz): **HACS → ⋮ → Custom
   repositories**, add `https://github.com/jcassar/ha-joomla` as an **Integration**, then download **Joomla**.
   (Or copy `custom_components/joomla` into Home Assistant's `config/custom_components/` folder.) Restart Home
   Assistant.
2. **Settings → Devices & services → Add integration → Joomla**: the site's address (for example
   `http://192.168.1.10`, the address of its home page) and the token. Turn off **Verify the certificate** only for
   an `https://` site with a self-signed certificate.
3. The last screen shows the site's **webhook address**, for example
   `http://192.168.1.20:8123/api/webhook/0f3c...`. Copy it for the plugin. It is shown again under the site's
   **Reconfigure**.

A new token later (the old one revoked or the user changed)? Home Assistant asks for it by itself; or use
**Reconfigure** to change the address, the certificate setting or the token (left empty, the token is kept).

## 3. Joomla: the plugin

1. Download `plg_system_homeassistant-<version>.zip` from the [latest release](https://github.com/jcassar/ha-joomla/releases/latest). (Or build it from a
   clone: `python tools/build_plugin.py` writes it into `dist/`.)
2. **System → Install → Extensions → Upload Package File**: the zip.
3. **System → Plugins → System - Home Assistant**: paste the webhook address, choose the events, set **Status**
   to **Enabled**, and **Save**. Saving sends a test event, and Joomla says whether Home Assistant received it.

The plugin's settings:

| Setting | What |
|---|---|
| Webhook address | The address from step 2.3 |
| Verify the certificate, Timeout (seconds) | For an `https://` Home Assistant, and how long to wait for it (3 s); events go out after the page is done |
| Sign-ins, Failed sign-ins, Sign-outs | Sign-outs are off by default |
| Sign-ins on | Site and Administrator, Site only, or Administrator only |
| Users, Content, Contact form, System | Each kind of event, on or off |
| Include the message | On by default: the contact form's text (its first 1000 characters) goes with the sender and subject; off sends only who wrote and the subject |

## Removing it

Delete the integration in Home Assistant (its device and entities go with it), uninstall **System - Home
Assistant** in Joomla, and disable the token on the `homeassistant` user, or delete the user.

[← Back to the README](../README.md)
