# KV Store

[![Maintainer: bastgau](https://img.shields.io/badge/maintainer-bastgau-orange?logo=github&logoColor=%23959da5&labelColor=%232d333a)](https://github.com/bastgau)
[![Made with Python](https://img.shields.io/badge/Made_with-Python-blue?style=flat&logo=python&logoColor=%23959da5&labelColor=%232d333a)](https://www.python.org/)
[![Made for Home Assistant](https://img.shields.io/badge/Made_for-Homeassistant-blue?style=flat&logo=homeassistant&logoColor=%23959da5&labelColor=%232d333a)](https://www.home-assistant.io/)
[![GitHub Release](https://img.shields.io/github/v/release/bastgau/ha-kv-store?logo=github&logoColor=%23959da5&labelColor=%232d333a&color=%230e80c0)](https://github.com/bastgau/ha-kv-store/releases)
[![HACS validation](https://github.com/bastgau/ha-kv-store/actions/workflows/validate-for-hacs.yml/badge.svg)](https://github.com/bastgau/ha-kv-store/actions/workflows/validate-for-hacs.yml)
[![HASSFEST validation](https://github.com/bastgau/ha-kv-store/actions/workflows/validate-with-hassfest.yml/badge.svg)](https://github.com/bastgau/ha-kv-store/actions/workflows/validate-with-hassfest.yml)

Persistent key/value store for Home Assistant, read and written through actions.

## Installation

### Installation via HACS

1. Add this repository as a custom repository to HACS:

[![Add Repository](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=bastgau&repository=ha-kv-store&category=Integration)

2. Use HACS to install the integration.
3. Restart Home Assistant.
4. Set up the integration using the UI:

[![Add Integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=kv_store)

### Manual Installation

1. Download the integration files from the GitHub repository.
2. Place the `kv_store` folder in the `custom_components` directory of Home Assistant.
3. Restart Home Assistant.
4. Set up the integration using the UI:

[![Add Integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=kv_store)

## Configuration

Settings, Devices & services, Add integration, KV Store, then confirm. There is nothing to fill in, and a single instance is allowed. The integration provides the three actions below and one diagnostic sensor.

The data is kept in `.storage/kv_store`, readable by Home Assistant only. It is included in Home Assistant backups and does not go through the recorder.

Expired keys are never returned. They are removed from the store at each `set` or `delete`, every 5 minutes, and when the integration starts.

### Diagnostic sensor

`sensor.kv_store_keys` ("KV Store Keys", on the "KV Store" service device) counts the keys that have not expired, across all namespaces. It is disabled by default: to enable it, open Settings, Devices & services, KV Store, the "KV Store" device, then the "Keys" entity, its settings, and turn on "Enabled". Home Assistant reloads the integration shortly after.

Its state is the number of keys. Its attribute `namespaces` lists, for each namespace, each key with its expiry time as an ISO 8601 string in UTC, or `null` for a key without `ttl`. Values are never shown.

```yaml
state: "2"
attributes:
  namespaces:
    notifications:
      backup_failed: "2026-12-11T13:05:00+00:00"
      disk_full: null
```

The sensor is updated right after each `set` and `delete`, and every 5 minutes. The recorder keeps its state, with long-term statistics, but not the `namespaces` attribute. To record nothing of it, exclude `sensor.kv_store_keys` in the recorder configuration, or leave it disabled.

## Actions

Keys are grouped by namespace. A value is any JSON: a string, a number, a boolean, `null`, a list or a dictionary.

### `kv_store.set`

Writes a key, replacing its previous value and expiry.

| Field       | Required | Description                                                                       |
| ----------- | -------- | --------------------------------------------------------------------------------- |
| `namespace` | yes      | Namespace of the key                                                              |
| `key`       | yes      | Key to write                                                                      |
| `value`     | yes      | Value, any JSON                                                                   |
| `ttl`       | no       | Lifetime in seconds (whole number, at least 1). Without it, the key never expires |

```yaml
action: kv_store.set
data:
  namespace: notifications
  key: backup_failed
  value: "{{ now().isoformat() }}"
  ttl: 86400
```

Values are stored as JSON: a date or time becomes its ISO 8601 string, and `get` returns that string. A value that JSON cannot hold (bytes, an integer beyond 64 bits) is refused with an error.

### `kv_store.get`

Reads one key, or every key of a namespace when `key` is left out. The answer is only available through `response_variable`.

| Field       | Required | Description                                  |
| ----------- | -------- | -------------------------------------------- |
| `namespace` | yes      | Namespace to read                            |
| `key`       | no       | Key to read. Without it, the whole namespace |

One key:

```yaml
action: kv_store.get
data:
  namespace: notifications
  key: backup_failed
response_variable: result
# result:
#   value: "2026-12-10T14:05:00+01:00"
```

A key that is absent or has expired, or a namespace that does not exist, gives `value: null`.

A whole namespace:

```yaml
action: kv_store.get
data:
  namespace: notifications
response_variable: notified
# notified:
#   entries:
#     backup_failed: "2026-12-10T14:05:00+01:00"
#     disk_full: "2026-12-09T08:00:00+01:00"
```

An unknown or empty namespace gives `entries: {}`. Expired keys are never returned.

In a template, read a key with `notified.entries.get('disk_full')` or `notified.entries['disk_full']`.

### `kv_store.delete`

Deletes one key, or the whole namespace when `key` is left out. Deleting a key or a namespace that does not exist does nothing.

| Field       | Required | Description                                    |
| ----------- | -------- | ---------------------------------------------- |
| `namespace` | yes      | Namespace of the key                           |
| `key`       | no       | Key to delete. Without it, the whole namespace |

```yaml
action: kv_store.delete
data:
  namespace: notifications
  key: backup_failed
```

## Removal

1. Settings, Devices & services, KV Store, then Delete. **This deletes `.storage/kv_store` and every key in it**; only the backups taken before keep the data. Reloading or disabling the integration keeps the data.
2. With HACS, remove the integration from HACS; otherwise delete the `custom_components/kv_store` folder.
3. Restart Home Assistant.

If the integration failed to set up (for example after installing an older version that cannot read the file), restore `.storage/kv_store` from a backup before deleting the entry if you want to keep the data: deleting it removes the file in every case.

## Known limitations

- **No direct read from a template.** A template cannot read the store: call `kv_store.get` with `response_variable` first, then use the response.
- **Keys named like a dictionary method.** A key named `items`, `keys`, `values`, `get`, `pop` or `update` must be read with brackets (`notified.entries['items']`): `notified.entries.items` is the method of the dictionary, not the value.
- **Recorder.** Every action call fires a `call_service` event that holds its fields, the value included, and the recorder stores it unless that event type is excluded in its configuration (which excludes every action call, not only these).
- **Delayed writes.** Changes are written to disk 10 s after the last change. A crash or a power cut loses what changed since the last 10 s without any `set` or `delete`, and a backup taken in that window may miss it. A normal restart loses nothing.
- **No size limit.** The whole store is kept in memory and rewritten at each write, and the response of a whole namespace is copied into automation traces: keep values small.
- **Sensor attribute.** The `namespaces` attribute of `sensor.kv_store_keys` has no size limit: it lists every key, and it is sent to every open frontend at each change. It is not recorded, but every user can see the key names and expiry times (never the values), and templates can read them. Leave the sensor disabled if that matters.
- **Polling switch.** Turning off "Enable polling for changes" in the integration's system options stops the purge every 5 minutes and the sensor update that goes with it. Expired keys are still never returned, and are still removed at each `set` or `delete` and at startup.
- **Do not edit `.storage/kv_store` by hand.** A malformed file makes the setup fail, or the actions fail later.

## Development

The repository comes with a devcontainer: open it in VS Code and choose "Reopen in Container". Then:

```bash
scripts/lint     # ruff, pylint, pyright, docstring-linter, Prettier
scripts/test     # pytest with the coverage gate
scripts/develop  # Home Assistant on http://localhost:8123, configuration in ./config
```

The scripts are described in [scripts/README.md](scripts/README.md). The development environment is managed by [ha-dev-environment](https://github.com/bastgau/ha-dev-environment): `uvx --from copier copier update` brings in its changes.

## License

MIT, see [LICENSE](LICENSE).
