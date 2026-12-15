<!-- Copyright (c) 2026 Cassar & Son Industries L.L.C. SPDX-License-Identifier: GPL-3.0-or-later -->
# Events

The Joomla plugin **System - Home Assistant** sends what happens on the site to the integration's webhook. Each
event:

- updates its **event entity** on the site's device (the event's details are its attributes), for dashboards and
  the logbook;
- is fired on Home Assistant's bus as **`joomla_event`**, with `type`, `entry_id`, `site`, `time` and the
  details, for automations.

| Event entity | Event types | Details |
|---|---|---|
| Sign-ins | `login`, `login_failed`, `logout` (off by default) | `username`, `client` (`site` or `administrator`), `ip`; `reason` for a failure |
| Content | `article_added`, `article_updated`, `article_published`, `article_unpublished`, `article_archived`, `article_trashed`, `article_deleted` | `article_id`, `title`, `by` (who), `client` |
| Users | `user_registered` (a visitor signed up), `user_added` (by an administrator), `user_deleted` | `user_id`, `username`, `name`, `needs_activation` |
| Contact form | `contact_submitted` | `contact`, `from_name`, `from_email`, `subject`, `message` (can be left out) |
| System | `joomla_updated`, `extension_installed`, `extension_updated`, `extension_uninstalled`, `config_saved`, `test` | versions, extension name and type, `offline`, `debug` |

Sign-ins through the API, Home Assistant's own among them, are never sent. Choose which events the plugin sends in
its settings ([installation](installation.md#3-joomla-the-plugin)).

## Examples

A failed sign-in on the phone, at most one a minute:

```yaml
alias: "Joomla: failed sign-in"
mode: single
max_exceeded: silent
triggers:
  - trigger: event
    event_type: joomla_event
    event_data:
      type: login_failed
actions:
  - action: notify.mobile_app_phone
    data:
      title: "Joomla: failed sign-in"
      message: >-
        {{ trigger.event.data.username or 'Unknown user' }} on the
        {{ 'administrator' if trigger.event.data.client == 'administrator' else 'site' }}
        from {{ trigger.event.data.ip or 'an unknown address' }}
      data:
        tag: joomla-login-failed
  - delay: "00:01:00"
```

Add `client: administrator` under `type: login_failed` for the administrator only. Replace
`notify.mobile_app_phone` with your phone's action (Developer tools → Actions → `notify.mobile_app`).

A new registration waiting for activation:

```yaml
triggers:
  - trigger: event
    event_type: joomla_event
    event_data:
      type: user_registered
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.needs_activation }}"
actions:
  - action: notify.mobile_app_phone
    data:
      message: "{{ trigger.event.data.name }} ({{ trigger.event.data.username }}) waits for activation"
```

[← Back to the README](../README.md)
