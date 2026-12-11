# KV Store: architecture

Design of the `kv_store` custom integration, for the ha-developer and ha-test-writer agents. It covers the whole integration: there is no separate `docs/design/` note because the integration is a single feature of modest size.

- Pinned Home Assistant: 2026.11.2 (`pyproject.toml`); minimum supported: 2026.11.0 (`.copier-answers.yml`, `hacs.json`).
- Checked against: the pinned source (`helpers/storage.py`, `core.py`, `config_entries.py`, `helpers/service.py`, `helpers/json.py`, `helpers/selector.py`, `setup.py`), hassfest at tag 2026.11.2 (`manifest.py`, `services.py`, `translations.py`, `config_schema.py`), and the developer docs (`dev_101_services.md`, `config_entries_index.md`, `creating_integration_manifest.md`, quality scale rules, blog posts of 2026-09-28 and 2026-09-30).
- Diagnostic sensor and coordinator (asked by the user on 2026-12-11, `CLAUDE.md`): checked against the pinned source `helpers/update_coordinator.py` (`DataUpdateCoordinator.__init__`, `_schedule_refresh`, `async_add_listener`, `async_update_listeners`, `async_config_entry_first_refresh`, `CoordinatorEntity`), `helpers/entity.py` (`_unrecorded_attributes`, `__init_subclass__`, `_state_info`), `components/recorder/db_schema.py` (`StateAttributes.shared_attrs_bytes_from_event`), `components/recorder/core.py`, `components/sensor/entity.py` and `components/sensor/recorder.py` (statistics), `const.py` (`EntityCategory`), `config_entries.py` (`async_forward_entry_setups`, `async_unload_platforms_or_raise`, `ConfigEntry.async_unload`, `_async_process_on_unload`), `core.py` (`StateMachine.async_set`), and the core integrations `dnsip`, `sql` (`_unrecorded_attributes`), `uptime` (service device) and `bsblan` (always-on coordinator listener).
- Where this design depends on a decision settled with the user (section 12), it says so with "(Q<n>)". Where it follows a recommendation on a question still open (section 12.2), it says "(Q<n>, open)".

## 1. Goal and scope

A persistent key/value store, in the manner of Redis, that automations read and write through actions. Keys are grouped by namespace; values are any JSON. The first consumer remembers, per Docker container, when it was last notified (see `CLAUDE.md`, "Origin").

In scope:

- A config flow with a single confirmation step; one config entry at most.
- Three actions: `kv_store.set`, `kv_store.get` (response only), `kv_store.delete`.
- Persistence in `.storage/kv_store` through `homeassistant.helpers.storage.Store`, with delayed writes.
- Per-key expiry (`ttl`), computed from a stored absolute time.
- A `DataUpdateCoordinator` that purges expired keys every 5 minutes (and once at setup), in addition to the purge on each write (Q18).
- One diagnostic sensor, disabled by default (Q20): the number of keys, with an unrecorded attribute listing each key and its expiry time (Q16).
- Translations of every user-facing string, action and entity icons.
- The integration tests (section 11).

Out of scope, and why:

- Any entity other than the diagnostic sensor: fixed decision ("one diagnostic sensor and no other entity").
- Values in the sensor: the attribute lists keys and expiry times only, as asked. Values may be large or secret (Q15) and would reach every frontend.
- Reading the store from a template: accepted limit in `CLAUDE.md`; `kv_store.get` with `response_variable` is the way.
- The `kv_store_changed` event: optional in `CLAUDE.md`, left out for now (Q3).
- Listing namespaces, reading several keys in one call, returning a key's remaining time to live, atomic operations such as increment or append: not in the specification, and the first consumer does not need them.
- Diagnostics: they would only dump the user's own data, which the file already shows; nothing to diagnose (no connection, no device).
- A backup platform (`backup.py` with `async_pre_backup` / `async_post_backup`) that would flush pending writes before a backup: a write younger than the save delay may be missing from a backup (section 7). Cheap to add later if that matters.
- Size or count limits: none for now, documented as a known limitation (Q8). This includes the sensor attribute (Q19).
- A base entity module (`entity.py`): there is a single entity class.

## 2. What does not apply from the template defaults

`CLAUDE.md` states that there is no external service. Consequences for the sections the role definition expects:

| Template default                                                                             | Here                                                                                                                                                                                                                                                                                                    |
| -------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Bundled client package, client boundary, client test scope                                   | Does not apply: `client_package` is empty, nothing is called over the network. `scripts/test` runs a single `integration` scope.                                                                                                                                                                        |
| `DataUpdateCoordinator`, update interval, polling                                            | Applies as internal housekeeping, not as a fetch (2026-12-11): every 5 minutes the coordinator purges expired keys and refreshes the sensor. Nothing is fetched; the data still changes only through actions and expiry. Section 4.10.                                                                  |
| Persisting the last fetched data, freshness at startup, fallback when the source fails       | Does not apply as written: the `Store` is not a cache of a remote source, it is the data itself. At startup the data is loaded, never "refreshed". Section 7 describes what a restart means here.                                                                                                       |
| Entities, platforms, `has_entity_name`, state and attribute limits                           | One diagnostic sensor (section 4.11). Its state is an integer, far below 255 characters. Its attribute (keys and expiry times, never values) is excluded from the recorder with `_unrecorded_attributes`, but it stays in the state machine and is sent to every frontend on each change (section 7.3). |
| Config entry `data` vs `options`, unique id, reauthentication, reconfiguration, options flow | Nothing to configure: `data` is `{}`, there are no options. No unique id: `single_config_entry` in the manifest enforces the single instance (the `unique-config-entry` rule exempts single-instance integrations). No credentials, so no reauthentication flow.                                        |
| `ConfigEntryNotReady`, `UpdateFailed`, `ConfigEntryAuthFailed`                               | Not raised by our code: there is no remote source that can be temporarily unavailable. A storage file that cannot be read makes the setup fail (section 8). `async_config_entry_first_refresh` turns an unexpected purge error into `ConfigEntryNotReady` (section 8).                                  |

## 3. Files

```
custom_components/kv_store/
    __init__.py          setup, unload and removal of the integration and its entry
    const.py             constants
    config_flow.py       the single-step config flow
    store.py             KvStore: the data in memory and its Store
    coordinator.py       KvStoreCoordinator (periodic purge) and KvStoreConfigEntry
    sensor.py            the diagnostic sensor
    services.py          action schemas and handlers
    manifest.json
    services.yaml
    icons.json
    translations/en.json
```

Plus `translations/fr.json` (Q10). No `strings.json`: Home Assistant loads a custom integration's translations from `translations/<language>.json` (`helpers/translation.py`), and hassfest validates `translations/en.json` for custom integrations (`script/hassfest/services.py`, `translations.py`). `strings.json` would only duplicate it. `[%key:...%]` references are resolved by core's build tooling only: do not use them.

`DOMAIN` moves from `__init__.py` to `const.py`; `__init__.py` imports it from there.

Imports: use `import probatio` (Home Assistant's validation engine since 2026.9; `voluptuous` is only an alias of it now) and `from homeassistant.helpers import config_validation as cv`.

## 4. Modules and public signatures

Signatures, not implementations. Every function and method gets a Google-style docstring with every argument documented (docstring-linter), and full typing (pyright runs in strict mode).

### 4.1 `const.py`

```python
DOMAIN: Final = "kv_store"
TITLE: Final = "KV Store"  # title of the config entry

STORAGE_KEY: Final = DOMAIN  # file .storage/kv_store (fixed decision)
STORAGE_VERSION: Final = 1
STORAGE_MINOR_VERSION: Final = 1
SAVE_DELAY: Final = 10  # seconds, see Q14

SERVICE_SET: Final = "set"
SERVICE_GET: Final = "get"
SERVICE_DELETE: Final = "delete"

ATTR_NAMESPACE: Final = "namespace"
ATTR_KEY: Final = "key"
ATTR_VALUE: Final = "value"
ATTR_TTL: Final = "ttl"

RESPONSE_VALUE: Final = "value"
RESPONSE_ENTRIES: Final = "entries"

UPDATE_INTERVAL: Final = timedelta(minutes=5)  # periodic purge (CLAUDE.md)
ATTR_NAMESPACES: Final = "namespaces"  # sensor attribute, name and shape: Q21 (open)
```

`PLATFORMS: Final = [Platform.SENSOR]` lives in `__init__.py`, its only user.

### 4.2 `store.py`

Owns the data in memory and the `Store` that persists it. Knows nothing about actions or their validation. All methods except the `async_` ones are synchronous and run in the event loop: there is no `await` between reading and modifying the data, so concurrent action calls cannot interleave.

```python
class StoredEntry(TypedDict):
    """One key as persisted."""

    value: JsonValueType          # from homeassistant.util.json
    expires_at: float | None      # POSIX timestamp in seconds (UTC); None = never expires


class StoredData(TypedDict):
    """The `data` part of the storage envelope (section 5)."""

    namespaces: dict[str, dict[str, StoredEntry]]


class KvStore:
    def __init__(self, hass: HomeAssistant) -> None: ...
    async def async_load(self) -> None: ...
    def get_value(self, namespace: str, key: str) -> JsonValueType: ...
    def get_entries(self, namespace: str) -> dict[str, JsonValueType]: ...
    def get_expiries(self) -> dict[str, dict[str, float | None]]: ...   # new (2026-12-11)
    def set_value(self, namespace: str, key: str, value: JsonValueType, ttl: int | None) -> None: ...
    def delete_key(self, namespace: str, key: str) -> None: ...
    def delete_namespace(self, namespace: str) -> None: ...
    def purge_expired(self) -> None: ...                                 # new (2026-12-11)
    async def async_flush(self) -> None: ...
    async def async_remove(self) -> None: ...
```

`KvStoreConfigEntry` moves out of `store.py` to `coordinator.py` (section 4.10), since `runtime_data` is now the coordinator. `store.py` no longer imports `ConfigEntry`.

Behaviour:

- `__init__`: creates `Store[StoredData](hass, STORAGE_VERSION, STORAGE_KEY, minor_version=STORAGE_MINOR_VERSION, atomic_writes=True, private=True)` and an empty `dict[str, dict[str, StoredEntry]]` of namespaces. `atomic_writes=True` adds an fsync before the rename, as the entity, device and area registries do: this file is the only copy of the data, and a file truncated by a power cut is moved aside by `Store` as corrupt, which would mean starting empty. Writes are grouped by `SAVE_DELAY`, so the fsync cost is negligible. `private=True` makes the file readable by Home Assistant's user only (mode 0600), as core's credential stores do, since a value may hold a secret (Q15).
- `async_load`: `await self._store.async_load()`; when it returns data, keep its `namespaces`. `None` (no file yet, or a corrupt file moved aside by `Store`) leaves the store empty. Only the top level is checked, by reading `namespaces`: a file without it makes the setup fail (section 8). The keys themselves are not validated: a key edited by hand without `expires_at` loads, then makes every read of its namespace and every write raise `KeyError`. Validating them would add a branch no behaviour reaches. No save at load.
- Expiry: a key is live while `expires_at is None` or `now < expires_at`, with `now = dt_util.utcnow().timestamp()`. It is expired from `expires_at` on (inclusive).
- `get_value`: the value of a live key; `None` when the namespace or the key is absent or the key has expired (Q5). Returns a deep copy (`copy.deepcopy`), so that a caller mutating the response (a Python script, another integration) cannot change the store behind its back.
- `get_entries`: `{key: value}` of the live keys of the namespace, values deep-copied; `{}` for an unknown namespace (Q5).
- `set_value`: writes `{"value": value, "expires_at": now + ttl if ttl else None}`, replacing any previous value and expiry of that key (Q7). `value` must already be normalised JSON (section 6.2: `services.py` does it).
- `delete_key`: removes the key if present; absent key or namespace is a no-op (Q6).
- `delete_namespace`: removes every key of the namespace; unknown namespace is a no-op (Q6).
- After each of the three mutations: drop expired keys and empty namespaces from the whole store, then schedule a save with `self._store.async_delay_save(self._as_stored, SAVE_DELAY)`. Always schedule, even when nothing changed: `async_delay_save` only reschedules a timer, and a "did anything change" branch buys nothing. Each call pushes the write back: `async_delay_save` writes `SAVE_DELAY` seconds after the last call, not the first. Purging here keeps `get` free of side effects and writes (Q4); this purge on write is kept alongside the periodic purge (Q18).
- `get_expiries` (new): `{namespace: {key: expires_at}}` of the live keys of every namespace, `expires_at` as stored (POSIX seconds or `None`); namespaces with no live key are left out. Values are never read. The returned dictionaries are new (built by comprehension), so the sensor cannot change the store through them. Used by the sensor for both its state and its attribute.
- `purge_expired` (new): the same purge as after a mutation (expired keys, then empty namespaces), but it schedules a save only when it removed something. It is called every 5 minutes: an unconditional save would rewrite and fsync the whole file every 5 minutes for nothing (`atomic_writes=True`). "Removed something" is `purged != self._namespaces` on the rebuilt dictionaries, one comparison and one `if`. Implementation: factor the purge of `_purge_and_schedule_save` into a private `_purge() -> bool` (returns whether anything was removed) used by both; the mutations still schedule unconditionally.
- `async_flush`: `await self._store.async_save(self._as_stored())`: writes now and cancels any pending delayed write (section 7, reload).
- `async_remove`: `await self._store.async_remove()`: cancels any pending write and deletes the file.
- `_as_stored() -> StoredData` (private): `{"namespaces": self._namespaces}`. Used both as the `data_func` of `async_delay_save` and by `async_flush`. The default `serialize_in_event_loop=True` is right: the dictionaries are only mutated in the event loop.

No migration code at version 1: `Store` calls `_async_migrate_func` only when the stored version differs from the current one.

### 4.3 `services.py`

Validation of the action input and translation between actions and `KvStore`.

```python
@callback
def async_setup_services(hass: HomeAssistant) -> None: ...

@callback
def _async_set(call: ServiceCall) -> None: ...
@callback
def _async_get(call: ServiceCall) -> ServiceResponse: ...
@callback
def _async_delete(call: ServiceCall) -> None: ...

def _get_coordinator(call: ServiceCall) -> KvStoreCoordinator: ...   # was _get_kv_store (2026-12-11)
```

Change of 2026-12-11: `runtime_data` is now the coordinator. `_get_kv_store` becomes `_get_coordinator` (same helper call, returns `entry.runtime_data`); the handlers use `coordinator.kv_store` where they used the store, and `_async_set` and `_async_delete` end with `coordinator.async_update_listeners()` so that the sensor reflects the change at once (Q17). `async_update_listeners` only calls the listeners (`helpers/update_coordinator.py`); unlike `async_set_updated_data` or `async_request_refresh`, it neither resets the 5-minute timer nor runs a refresh, so a consumer writing more often than every 5 minutes cannot starve the periodic purge. When the sensor is disabled the call reaches only the always-on listener (Q24, open), a no-op. `_async_get` does not notify: it changes nothing.

- The handlers must be `@callback` (or `async def`). A plain synchronous function would be run in the executor by `ServiceRegistry._execute_service`, mutating the store from another thread.
- `async_setup_services` registers the three actions with `hass.services.async_register`: `set` and `delete` with the default `SupportsResponse.NONE`, `get` with `SupportsResponse.ONLY` (fixed decision). Not admin-only (Q13).
- `_get_coordinator` (formerly `_get_kv_store`): `service.async_get_config_entry(call.hass, DOMAIN, None).runtime_data` (from `homeassistant.helpers import service`). With `entry_id=None` this helper finds the single entry of the domain and raises a translated `ServiceValidationError` when there is none (or it is disabled) or when it is not loaded. There is no `config_entry_id` field: see section 13.
- `_async_set`: normalise `call.data[ATTR_VALUE]` (section 6.2), then `set_value(namespace, key, value, call.data.get(ATTR_TTL))`, then `async_update_listeners()`. A rejected value raises before anything changes, so no notification.
- `_async_get`: `{RESPONSE_VALUE: get_value(...)}` when `key` is given, else `{RESPONSE_ENTRIES: get_entries(...)}`.
- `_async_delete`: `delete_key` when `key` is given, else `delete_namespace`, then `async_update_listeners()`.

Schemas (`probatio.Schema`, unknown fields rejected by default):

| Action   | Field       | Marker   | Validator                                                   |
| -------- | ----------- | -------- | ----------------------------------------------------------- |
| `set`    | `namespace` | Required | `probatio.All(cv.string, probatio.Length(min=1))`           |
| `set`    | `key`       | Required | same                                                        |
| `set`    | `value`     | Required | `cv.match_all` (any value, `null` included)                 |
| `set`    | `ttl`       | Optional | `probatio.All(probatio.Coerce(int), probatio.Range(min=1))` |
| `get`    | `namespace` | Required | `probatio.All(cv.string, probatio.Length(min=1))`           |
| `get`    | `key`       | Optional | same                                                        |
| `delete` | `namespace` | Required | same                                                        |
| `delete` | `key`       | Optional | same                                                        |

`cv.string` turns numbers into their text (`key: 123` becomes `"123"`) and rejects `None`, lists and mappings. Namespaces and keys are compared exactly: case-sensitive, no trimming. Note that `cv.positive_int` would accept `0`, hence the explicit `Range(min=1)`.

### 4.4 `__init__.py`

```python
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS: Final = [Platform.SENSOR]

async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool: ...
async def async_setup_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None: ...
async def async_unload_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None: ...
async def async_remove_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None: ...
```

- `CONFIG_SCHEMA`: hassfest requires one when `async_setup` exists; this one logs a clear message if someone adds `kv_store:` to `configuration.yaml`.
- `async_setup`: `async_setup_services(hass)`, return `True` (`setup.py` still requires a boolean from `async_setup`). Registering here, not in `async_setup_entry`, is the `action-setup` rule: the actions exist even when the entry is not loaded, so automations validate and a call gets an explicit error.
- `async_setup_entry`, in this order (2026-12-11):
  1. `kv_store = KvStore(hass)`, `await kv_store.async_load()`.
  2. `coordinator = KvStoreCoordinator(hass, entry, kv_store)`.
  3. `await coordinator.async_config_entry_first_refresh()`: purges the keys that expired while Home Assistant was down (Q25, open). It must run while the entry is `SETUP_IN_PROGRESS`, which is the case here.
  4. `entry.runtime_data = coordinator`: before the platforms are forwarded, since the sensor reads it.
  5. `entry.async_on_unload(coordinator.async_add_listener(lambda: None))`: the always-on listener (Q24, open, section 4.10). Added after the first refresh, it schedules the first periodic refresh 5 minutes later.
  6. `await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)`.

  Returns `None`: since 2026.11.0, `config_entries` expects `None` and raises on failure (`_async_process_entry_method_result`; a boolean is still tolerated from custom integrations but reported). The minimum version 2026.11.0 has this behaviour; 2026.10 did not.

- `async_unload_entry`, in this order (2026-12-11):
  1. `await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)` (pinned `config_entries.py`): raises `ConfigEntryError` (`unload_platforms_failed`) when a platform fails to unload, which fits the `None` return. The entry then ends in "failed unload"; the old `Store`'s pending write still happens on its own.
  2. `await entry.runtime_data.async_shutdown()`: cancels the periodic refresh before the flush. Without it, the timer could fire while the flush awaits the executor, purge, and schedule a delayed write on the old `Store` after the flush, the stale-write race of section 7.2. `async_shutdown` also runs later through the `async_on_unload` the coordinator registers itself (`DataUpdateCoordinator.__init__`); it is idempotent.
  3. `await entry.runtime_data.kv_store.async_flush()`.

  Returns `None`.

- `async_remove_entry`: `await KvStore(hass).async_remove()` (Q9). Home Assistant unloads the entry before removing it, so the flush has already run and no delayed write can recreate the file afterwards. A fresh `KvStore` is used because `runtime_data` is deleted at unload. Home Assistant removes the sensor's registry entry (and the device, Q23 open) with the config entry: no code.

### 4.5 `config_flow.py`

```python
class KvStoreConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult: ...
```

`user_input is None`: `self.async_show_form(step_id="user")` (no fields: a confirmation). Otherwise `self.async_create_entry(title=TITLE, data={})`. Same pattern as the core `sun` and `profiler` flows. The second-instance check needs no code: with `single_config_entry: true`, the flow manager aborts a new flow with reason `single_instance_allowed`, translated by the `homeassistant` domain, before the step runs (`config_entries.py`), so no `abort` key is needed in the translations.

### 4.6 `manifest.json`

```json
{
  "domain": "kv_store",
  "name": "KV Store",
  "codeowners": ["@bastgau"],
  "config_flow": true,
  "documentation": "https://github.com/bastgau/ha-kv-store",
  "integration_type": "service",
  "iot_class": "calculated",
  "issue_tracker": "https://github.com/bastgau/ha-kv-store/issues",
  "requirements": [],
  "single_config_entry": true,
  "version": "0.0.0"
}
```

- `config_flow` and `single_config_entry`: fixed decisions (config flow, single instance).
- `integration_type` and `iot_class`: Q11. hassfest requires an `iot_class` for custom integrations too ("Domain is missing an IoT Class").
- Keys sorted as hassfest wants: `domain`, `name`, then alphabetical. `version` is set by the release process.
- No `quality_scale` key (Q12).
- Unchanged by the sensor and coordinator (2026-12-11): a platform needs no manifest key (no `dependencies` on `sensor`), and `iot_class: calculated` still describes an integration that computes its own data. `version` is bumped by the release process as usual.

### 4.7 `services.yaml`

Names and descriptions live in the translations, not here.

```yaml
set:
  fields:
    namespace:
      required: true
      example: "docker_uptime"
      selector:
        text:
    key:
      required: true
      example: "portainer"
      selector:
        text:
    value:
      required: true
      example: "2026-12-10T14:05:00+01:00"
      selector:
        object:
    ttl:
      example: 86400
      selector:
        number:
          min: 1
          step: 1
          mode: box
          unit_of_measurement: s
get:
  fields:
    namespace:
      required: true
      example: "docker_uptime"
      selector:
        text:
    key:
      example: "portainer"
      selector:
        text:
delete:
  fields:
    namespace:
      required: true
      example: "docker_uptime"
      selector:
        text:
    key:
      example: "portainer"
      selector:
        text:
```

The `object` selector is a YAML editor in the UI and accepts any value. The `number` selector in `box` mode needs no `max` (`helpers/selector.py`: `min` and `max` are only required in slider mode).

### 4.8 `icons.json`

```json
{
  "entity": {
    "sensor": {
      "key_count": { "default": "mdi:database" }
    }
  },
  "services": {
    "delete": { "service": "mdi:database-remove" },
    "get": { "service": "mdi:database-search" },
    "set": { "service": "mdi:database-edit" }
  }
}
```

The action icons exist in the Material Design Icons repository (checked). hassfest requires action icons from core integrations only; they are cheap and the action editor shows them. The `entity` block (2026-12-11) gives the sensor its icon through its translation key (`icon-translations` rule) instead of `_attr_icon`; `mdi:database` belongs to the same family as the action icons.

### 4.9 `translations/en.json`

```json
{
  "config": {
    "step": {
      "user": {
        "description": "Set up KV Store? It adds the actions kv_store.set, kv_store.get and kv_store.delete, which store values that your automations can read back later."
      }
    }
  },
  "entity": {
    "sensor": {
      "key_count": {
        "name": "Keys",
        "state_attributes": {
          "namespaces": {
            "name": "Keys and expiry times"
          }
        }
      }
    }
  },
  "exceptions": {
    "value_not_json": {
      "message": "The value for key {key} in namespace {namespace} cannot be stored: it is not a JSON value."
    }
  },
  "services": {
    "delete": {
      "name": "Delete",
      "description": "Deletes one key, or every key of the namespace when no key is given.",
      "fields": {
        "key": {
          "name": "Key",
          "description": "Key to delete. Leave empty to delete every key of the namespace."
        },
        "namespace": {
          "name": "Namespace",
          "description": "Namespace the key belongs to."
        }
      }
    },
    "get": {
      "name": "Get",
      "description": "Reads one key, or every key of the namespace when no key is given. Call it with a response variable.",
      "fields": {
        "key": {
          "name": "Key",
          "description": "Key to read. Leave empty to read every key of the namespace."
        },
        "namespace": {
          "name": "Namespace",
          "description": "Namespace to read from."
        }
      }
    },
    "set": {
      "name": "Set",
      "description": "Stores a value under a key of a namespace, replacing the previous value and expiry of that key.",
      "fields": {
        "key": {
          "name": "Key",
          "description": "Key to write."
        },
        "namespace": {
          "name": "Namespace",
          "description": "Namespace the key belongs to, for example docker_uptime."
        },
        "ttl": {
          "name": "Time to live",
          "description": "Number of seconds after which the key expires. Leave empty for a key that never expires."
        },
        "value": {
          "name": "Value",
          "description": "Any JSON value: text, number, boolean, list, object or null."
        }
      }
    }
  }
}
```

The wording of the `delete` and `get` descriptions follows Q5 and Q6. `translations/fr.json` (Q10) mirrors these keys.

Additions of 2026-12-11: the `entity` block above. The `state_attributes` key follows the attribute name (Q21, open). The entity name "Keys" assumes the device of Q23 (open), which prefixes it ("KV Store Keys", `sensor.kv_store_keys`); without a device the name must carry the integration's name (Q23). In `translations/fr.json`:

```json
"entity": {
  "sensor": {
    "key_count": {
      "name": "Clés",
      "state_attributes": {
        "namespaces": {
          "name": "Clés et dates d'expiration"
        }
      }
    }
  }
}
```

The config step description may also mention the sensor ("... and a diagnostic sensor that counts the keys"; fr: "... et un capteur de diagnostic qui compte les clés"). Wording only, section 14.

### 4.10 `coordinator.py` (new, 2026-12-11)

```python
type KvStoreConfigEntry = ConfigEntry[KvStoreCoordinator]

_LOGGER = logging.getLogger(__name__)


class KvStoreCoordinator(DataUpdateCoordinator[None]):
    config_entry: KvStoreConfigEntry

    def __init__(self, hass: HomeAssistant, config_entry: KvStoreConfigEntry, kv_store: KvStore) -> None: ...

    @override
    async def _async_update_data(self) -> None: ...

    kv_store: KvStore   # public attribute, set in __init__
```

- `__init__`: `super().__init__(hass, _LOGGER, config_entry=config_entry, name=DOMAIN, update_interval=UPDATE_INTERVAL)`, then `self.kv_store = kv_store`. Pass `config_entry` explicitly: the pinned constructor reports a missing one (it only ignores the report for custom integrations, and falls back to a context variable). With a config entry, the coordinator registers its own `async_shutdown` on unload, and `async_config_entry_first_refresh` is allowed. Default `always_update=True`: the data is `None`, so with `False` the listeners would never be called after a purge.
- `_async_update_data`: `self.kv_store.purge_expired()`, returns `None`. No `await`: the purge is atomic with respect to the action handlers (section 9). Nothing to fetch, no `UpdateFailed` to raise: the purge has no failure mode other than a store edited by hand (section 8).
- Why `DataUpdateCoordinator[None]` rather than a snapshot as `data`: the sensor must also change right after each `set` and `delete` (Q17). If the data were a snapshot, the handlers would have to push one with `async_set_updated_data`, which resets the 5-minute timer at each write and could postpone the periodic purge indefinitely for a frequent writer. With no data, the sensor reads the store itself (`get_expiries`) whenever it is told to write its state, by a refresh or by `async_update_listeners`.
- `KvStoreConfigEntry` lives here (it moves from `store.py`): `services.py`, `sensor.py` and `__init__.py` import it from here, and `coordinator.py` imports only `store.py` and `const.py`, so there is no cycle. The `type` statement is evaluated lazily, so the forward reference to `KvStoreCoordinator` is fine.

Scheduling, as in the pinned `helpers/update_coordinator.py`:

- The periodic refresh is scheduled only while the coordinator has at least one listener (`async_add_listener` schedules on the first one, removing the last one unschedules). The sensor is disabled by default (Q20), so it adds no listener until the user enables it: without another listener, the periodic purge would never run. Hence the always-on no-op listener of section 4.4, step 5, the pattern core's `bsblan` uses (`entry.async_on_unload(slow_coordinator.async_add_listener(lambda: None))`). Q24 (open) asks whether the purge should indeed run regardless of the sensor.
- The interval is counted from the end of the previous refresh (`loop.call_at`, with a random offset of 0.05 to 0.5 s), not aligned to the clock.
- `pref_disable_polling` ("Enable polling for changes" off in the entry's system options) stops the periodic refresh (`_schedule_refresh` returns early). The first refresh at setup, the purge on write and the filter on read still run, so nothing incorrect is ever served; only the periodic cleanup and the 5-minute sensor update stop. Documented, no code.
- The generic `homeassistant.update_entity` action on the sensor calls `CoordinatorEntity.async_update`, which requests a (debounced) refresh, that is a purge. Harmless.
- No refresh runs once Home Assistant is stopping (`_async_refresh` checks `hass.is_stopping` for scheduled runs).

### 4.11 `sensor.py` (new, 2026-12-11)

```python
PARALLEL_UPDATES = 0

async def async_setup_entry(
    hass: HomeAssistant,
    entry: KvStoreConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None: ...


class KvStoreKeyCountSensor(CoordinatorEntity[KvStoreCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "key_count"
    _attr_entity_category = EntityCategory.DIAGNOSTIC          # homeassistant.const
    _attr_entity_registry_enabled_default = False              # Q20
    _unrecorded_attributes = frozenset({ATTR_NAMESPACES})      # class attribute, see below

    def __init__(self, coordinator: KvStoreCoordinator) -> None: ...

    @property
    @override
    def native_value(self) -> int: ...

    @property
    @override
    def extra_state_attributes(self) -> dict[str, dict[str, dict[str, str | None]]]: ...
```

- `async_setup_entry`: `async_add_entities([KvStoreKeyCountSensor(entry.runtime_data)])`. `PARALLEL_UPDATES = 0`: coordinator-based, no per-entity update (`parallel-updates` rule).
- `__init__`: `super().__init__(coordinator)`; `self._attr_unique_id = f"{coordinator.config_entry.entry_id}_key_count"`. The entry id is stable for the life of the entry and there is one entry at most. Device (Q23, open, recommended): `self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)}, name=coordinator.config_entry.title, entry_type=DeviceEntryType.SERVICE)`, as core's `uptime` does.
- `native_value`: the total number of live keys across all namespaces, `sum(len(keys) for keys in kv_store.get_expiries().values())`. "Number of keys" is read as the total; the attribute gives the per-namespace detail. Live at the time the state is written: a key that expired since the last purge is not counted, even before the next purge removes it.
- `extra_state_attributes`: `{ATTR_NAMESPACES: {namespace: {key: expiry}}}` (shape: Q21, open), where `expiry` is `dt_util.utc_from_timestamp(expires_at).isoformat()` (for example `"2026-12-11T13:05:00+00:00"`) or `None` for a key without `ttl` (Q16). An ISO string rather than a `datetime`: the state machine keeps the Python object, so a `datetime` would reach templates as a `datetime` but the frontend as a string; a string is the same everywhere. UTC, as stored; `as_datetime(...) | as_local` in a template. Both properties call `get_expiries()`: two cheap passes over tens of keys, simpler than caching.
- No `state_class`, no unit, no device class (Q22, open, recommended): no long-term statistics. A state class would make the state numeric and compile statistics every 5 minutes, kept forever (`components/sensor/recorder.py` selects sensors by `state_class` alone).
- `available`: `CoordinatorEntity` returns `coordinator.last_update_success`; it is `False` only after a failing purge (section 8).
- The state is written when the coordinator calls the listeners: after each periodic refresh, and after each `set` and `delete` (Q17). An unchanged state and unchanged attributes produce no `state_changed` event (`StateMachine.async_set` fires `state_reported` instead), so a quiet store costs no recorder row every 5 minutes. This also argues for an absolute expiry over a countdown (Q16), which would change the attribute at every refresh.

Example, after `set docker_uptime/grafana` with a `ttl` and `set docker_uptime/portainer` without:

```yaml
# sensor.kv_store_keys (with the device of Q23)
state: "2"
attributes:
  namespaces:
    docker_uptime:
      grafana: "2026-12-11T13:05:00+00:00"
      portainer: null
  friendly_name: KV Store Keys
```

(The icon comes from `icons.json` through the translation key: it is resolved by the frontend, not a state attribute.)

How the attribute stays out of the recorder, verified in the pinned source:

- `Entity.__init_subclass__` computes, once per class, the union of `_entity_component_unrecorded_attributes` (for sensors: `options`) and the class's `_unrecorded_attributes`. It must therefore be a class attribute; setting it in `__init__` has no effect.
- When the entity is added, `Entity` stores that union in its `_state_info`, which `async_set` attaches to every `State` (`State.state_info`).
- The recorder (`StateAttributes.shared_attrs_bytes_from_event`) drops those keys before serialising the attributes. The `states` row is still written on every `state_changed` (state or any attribute changed), with the remaining attributes (`friendly_name`, `icon` if any).
- Core examples: `dnsip` (`frozenset({"resolver", "querytype", "ip_addresses"})`), `husqvarna_automower`, `sql` (`MATCH_ALL`).

What the recorder does not cover: the attribute is in the state machine, so it is sent over the websocket to every subscribed frontend on each change, is visible to every user (key names and expiry times, never values), and is readable by templates (`state_attr('sensor.kv_store_keys', 'namespaces')`). No cap on its size (Q19): a known limitation for the README.

## 5. Stored data

File `.storage/kv_store`, written by `Store` (envelope `version`, `minor_version`, `key`, `data`):

```json
{
  "version": 1,
  "minor_version": 1,
  "key": "kv_store",
  "data": {
    "namespaces": {
      "docker_uptime": {
        "grafana": {
          "value": "2026-12-09T08:00:00+01:00",
          "expires_at": 1796994300.0
        },
        "portainer": {
          "value": "2026-12-10T14:05:00+01:00",
          "expires_at": null
        }
      }
    }
  }
}
```

(`1796994300.0` is 2026-12-11T13:05:00+00:00.)

- `namespaces` is wrapped in an object rather than being `data` itself, so that a later top-level field (for example metadata) is an additive, minor-version change.
- Every key carries both `value` and `expires_at`; `expires_at` is an absolute POSIX timestamp in seconds (UTC), or `null`. Storing the absolute time, not the `ttl`, is what makes expiry survive a restart without a timer (section 7).
- A namespace exists only while it holds keys: removing the last key removes the namespace.
- The file may still contain keys that have expired since the last write: they are never returned (filtered on read) and disappear at the next write, at the next periodic purge (every 5 minutes, then written `SAVE_DELAY` later) or at the purge of the next setup, whichever comes first (Q4, Q18).
- The format is unchanged by the sensor and coordinator: the sensor shows `expires_at`, which is already stored. Showing the original `ttl` would have needed a new field (Q16 settled on the expiry time).
- Versioning policy: an additive change that older code can ignore bumps `STORAGE_MINOR_VERSION` (`Store` accepts a different minor version of the same major version without migration). An incompatible change bumps `STORAGE_VERSION` and needs a `Store` subclass overriding `_async_migrate_func(old_major_version, old_minor_version, old_data)`; `Store` saves the migrated data itself. A file with a higher major version than the code knows (after a downgrade) raises `UnsupportedStorageVersionError` and the setup fails; the file stays as it is until the entry is removed, which deletes it (Q9).

## 6. Actions

### 6.1 Behaviour

| Action            | Fields                                                 | Effect                                                                                          | Response                 |
| ----------------- | ------------------------------------------------------ | ----------------------------------------------------------------------------------------------- | ------------------------ |
| `kv_store.set`    | `namespace`, `key`, `value`, `ttl` (seconds, optional) | Writes the key; replaces its value and its expiry (no `ttl` means it never expires) (Q7)        | none                     |
| `kv_store.get`    | `namespace`, `key` (optional)                          | Reads one key, or every live key of the namespace                                               | `{value}` or `{entries}` |
| `kv_store.delete` | `namespace`, `key` (optional)                          | Deletes the key, or the whole namespace without `key` (Q6); absent key or namespace: no-op (Q6) | none                     |

`kv_store.get` is `SupportsResponse.ONLY`: Home Assistant itself rejects a call without `return_response` / `response_variable` (`ServiceValidationError`, key `service_lacks_response_request`).

### 6.2 Value normalisation in `kv_store.set`

Before storing, the handler converts the value to exactly what will be read back after a restart:

```python
value = json_loads(json_bytes(call.data[ATTR_VALUE]))
```

(`json_bytes` from `homeassistant.helpers.json`, `json_loads` from `homeassistant.util.json`.) A `TypeError` (orjson's `JSONEncodeError` is a subclass) becomes `ServiceValidationError(translation_domain=DOMAIN, translation_key="value_not_json", translation_placeholders={"namespace": ..., "key": ...})`.

Why it is needed, verified with the pinned version:

- Home Assistant's YAML loader turns an unquoted `value: 2026-12-10` into a `datetime.date` and `2026-12-10T14:05:00+01:00` into a `datetime`. Stored as is, `get` would return a `datetime` (rendered `2026-12-10 14:05:00+01:00`, with a space) until the next restart, then the ISO string. After normalisation it is always the ISO string `2026-12-10T14:05:00+01:00`.
- Tuples and sets (possible from templates) become lists; mapping keys that are not strings become strings; `NaN` becomes `null`. Same before and after a restart.
- Values JSON cannot hold (bytes, complex numbers, integers beyond 64 bits, arbitrary objects; a template such as `{{ [b'x'] }}` produces one) are rejected. Without this check, the value would sit in memory and `Store` would fail every later write of the whole file with only a log line (`_async_handle_write_data` catches `SerializationError`): every later change, to any key, would be lost at the next restart.
- It also copies the value, so the store never shares a list or mapping with the caller.

### 6.3 Responses of `kv_store.get`

Keys `value` and `entries` only: never `items`, `keys`, `values` or `get` (fixed decision).

One key that exists:

```yaml
action: kv_store.get
data:
  namespace: docker_uptime
  key: portainer
response_variable: result
# result:
value: "2026-12-10T14:05:00+01:00"
```

A key that is absent or has expired, or a namespace that does not exist (Q5):

```yaml
value: null
```

A whole namespace:

```yaml
action: kv_store.get
data:
  namespace: docker_uptime
response_variable: notified
# notified:
entries:
  grafana: "2026-12-09T08:00:00+01:00"
  portainer: "2026-12-10T14:05:00+01:00"
```

An unknown or empty namespace (Q5):

```yaml
entries: {}
```

Values keep their JSON type: after `value: {count: 3, tags: [a, b]}`, `get` returns `value: {count: 3, tags: [a, b]}`.

Reading in a template: `notified.entries.get(container)` or `notified.entries[container]`. The keys inside `entries` are the user's own keys: a key named like a mapping method (`items`, `keys`, `values`, `get`, `pop`, `update`...) must be read with brackets, never with `notified.entries.items`. This belongs in the README's known limitations.

### 6.4 The first consumer, for reference

Outside this repository. One `get` of the namespace per run, then one `set` per notified container:

```yaml
- action: kv_store.get
  data:
    namespace: docker_uptime
  response_variable: notified
# for each "low" container running for at least 3 h:
#   last = notified.entries.get(container)
#   notify when last is none or as_datetime(last) < start of the container
- action: kv_store.set
  data:
    namespace: docker_uptime
    key: "{{ container }}"
    value: "{{ now().isoformat() }}"
```

## 7. Data flow, lifecycle and restarts

### 7.1 Lifecycle

1. Home Assistant starts; the integration has a config entry, so `async_setup` runs once and registers the three actions.
2. `async_setup_entry` loads `.storage/kv_store` into a `KvStore`, creates the coordinator, purges once (first refresh), stores the coordinator in `entry.runtime_data`, adds the always-on listener and forwards the `sensor` platform (section 4.4). From here the actions work. The sensor is created in the entity registry, disabled (Q20): it has no state until the user enables it, after which Home Assistant reloads the entry.
3. Each `set` or `delete` changes the dictionaries in memory, purges expired keys, pushes the write back to `SAVE_DELAY` seconds after this call (`async_delay_save` debounces), and tells the coordinator's listeners, so an enabled sensor writes its new state at once (Q17). Several calls in a row (one per container) produce a single write, 10 s after the last one.
4. `get` reads from memory only; it never writes and never notifies.
5. Every 5 minutes: the coordinator purges expired keys (a save is scheduled only if one was removed) and the enabled sensor writes its state.
6. Unload (reload, disable, or before removal): platforms unloaded, coordinator shut down, data written now (section 4.4). The actions stay registered and answer with Home Assistant's "not loaded" error.
7. Removal: `async_remove_entry` deletes the file (Q9); Home Assistant removes the sensor's registry entry (and device).

Scheduled things: `Store`'s delayed write, which `Store` cancels or performs itself, and the coordinator's refresh timer, re-created at each setup and cancelled at unload. Nothing time-dependent lives only in memory: expiry is computed from `expires_at` and the current time at each read and at each state write of the sensor.

### 7.2 Across a restart

- Clean stop or restart: `async_delay_save` registers a listener on `EVENT_HOMEASSISTANT_FINAL_WRITE`, so `Store` writes any pending change during shutdown. Nothing is lost.
- Crash or power cut: the changes not yet written are lost, that is everything changed since the last pause of `SAVE_DELAY` seconds (10 s) without any `set` or `delete`, since each call pushes the write back. For the first consumer (a burst every 5 min) this means at most the notifications of the last burst sent again (Q14). A consumer that writes more often than every 10 s postpones the write for as long as it keeps writing. With `atomic_writes=True` the file is either the previous or the new version, never a truncated one.
- At startup: the file is loaded; nothing is fetched. Keys keep their absolute expiry: a key with `ttl: 3600` set 50 minutes before a 20-minute downtime has expired when Home Assistant is back, and `get` returns `null` for it. The first refresh removes it from memory, and the file is rewritten `SAVE_DELAY` later (Q25, open). The sensor needs no `RestoreEntity`: its state and attribute are recomputed from the store. The 5-minute timer restarts from the setup; no time of the last purge is persisted, since a purge costs nothing.
- Between `async_setup` and the end of `async_setup_entry` an action call fails with the "not loaded" error. In practice automations trigger after the integrations are set up; the first consumer runs on a 5-minute time pattern.
- Reload: unload stops the coordinator, writes the data immediately, then setup reads it back. This flush is required, and so is stopping the coordinator before it (section 4.4). Without it, the new `KvStore` would read the file without the changes still waiting in the old `Store` (and, after a first installation, `Store`'s preload cache would even report the file as absent, since it is only invalidated by a write), then the old `Store`'s timer would write its stale copy, and the next write of the new one would overwrite it: changes lost.
- Corrupt file (invalid JSON): `Store` renames it to `kv_store.corrupt.<time>`, logs an error and raises a critical repair issue (`storage_corruption`); the integration starts empty. No code of ours is involved.
- File in an invalid shape (edited by hand) or from a newer major version: the setup fails (section 8); the file stays as it is for the user to fix or restore. Removing the failed entry deletes it like any removal (Q9): restore it from a backup first if the data matters.
- Backups: `.storage/kv_store` is part of every Home Assistant backup, as it is on disk at that moment; a change younger than `SAVE_DELAY` may be missing (no backup platform, section 1). Restoring a backup restores the store as it was then.

### 7.3 Recorder

The values do not go through the recorder. The sensor (2026-12-11), once enabled, does in part:

- Its state (the number of keys) is recorded like any state, in the `states` table, kept for the recorder's `purge_keep_days` (10 by default). One row per change of the count or of the attribute: after a `set` that adds a key or changes an expiry, after a `delete` that removes one, after a purge that removes one. A `set` that rewrites the same key with the same expiry (no `ttl`) changes nothing and writes no row.
- Its attribute (keys and expiry times) is not recorded (`_unrecorded_attributes`, section 4.11), but each change of it alone still writes a `states` row, with the same state and without the attribute.
- No long-term statistics: no state class (Q22, open).
- To record nothing at all of the sensor, exclude `sensor.kv_store_keys` in the recorder configuration, or leave it disabled.

One caveat, inherent to Home Assistant and not specific to this integration: every action call fires a `call_service` event whose data includes the call's fields, and the recorder stores all events not excluded in its configuration. Each `kv_store.set` therefore leaves its `namespace`, `key`, `value` and `ttl` in the recorder's `events` table until purged. To avoid it, exclude the `call_service` event type in the recorder configuration (this excludes every action call, not only these). This also argues against putting values in a `kv_store_changed` event (Q3).

## 8. Errors

| Case                                                                                    | Where                                                          | Exception                                                                              | What the user sees                                                                                                          |
| --------------------------------------------------------------------------------------- | -------------------------------------------------------------- | -------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Missing field, unknown field, empty `namespace` or `key`, `ttl` below 1 or not a number | Schema, before the handler (`ServiceRegistry`)                 | `probatio.Invalid`                                                                     | The action fails with the validation message (automation trace, UI toast)                                                   |
| `kv_store.get` called without a response variable                                       | Home Assistant core                                            | `ServiceValidationError` (`homeassistant`, `service_lacks_response_request`)           | "The action requires responses and must be called with return_response=True."                                               |
| No config entry, or entry disabled                                                      | `service.async_get_config_entry`                               | `ServiceValidationError` (`homeassistant`, `service_found_no_config_entry_for_domain`) | "Could not find config entry for integration kv_store."                                                                     |
| Entry not loaded (failed setup, unloaded)                                               | `service.async_get_config_entry`                               | `ServiceValidationError` (`homeassistant`, `service_config_entry_not_loaded`)          | "Config entry KV Store for integration kv_store is not loaded."                                                             |
| `value` cannot be stored as JSON                                                        | `_async_set`                                                   | `ServiceValidationError` (`kv_store`, `value_not_json`)                                | "The value for key ... in namespace ... cannot be stored: it is not a JSON value."                                          |
| `get` of an absent or expired key, unknown namespace                                    | none                                                           | none (Q5)                                                                              | `value: null` / `entries: {}`                                                                                               |
| `delete` of an absent key or namespace                                                  | none                                                           | none (Q6)                                                                              | nothing                                                                                                                     |
| Second config flow                                                                      | Flow manager                                                   | abort `single_instance_allowed` (`homeassistant` translations)                         | "Already configured. Only a single configuration is possible."                                                              |
| Storage file unreadable (permissions), invalid shape, newer major version               | `async_setup_entry` (`Store.async_load`, `KvStore.async_load`) | propagates (`HomeAssistantError`, `KeyError`, `UnsupportedStorageVersionError`)        | Entry in "Failed to set up", error in the log; actions answer "not loaded"; file kept until the entry is removed            |
| Corrupt JSON file                                                                       | `Store`                                                        | none raised: file moved aside, repair issue, empty store                               | Critical repair issue from Home Assistant                                                                                   |
| A delayed write fails (disk full, permissions)                                          | `Store`                                                        | none raised: logged by `Store` ("Error writing config for kv_store")                   | Log error; the data stays in memory and the next write retries                                                              |
| A key edited by hand without `expires_at`, at the first refresh (setup)                 | `_async_update_data` (`purge_expired`)                         | `KeyError`, logged by the coordinator, turned into `ConfigEntryNotReady`               | Entry in "Retrying setup", retried with back-off until the file is fixed (before: setup succeeded, then every write failed) |
| A platform fails to unload                                                              | `async_unload_platforms_or_raise`                              | `ConfigEntryError` (`homeassistant`, `unload_platforms_failed`)                        | Entry in "Failed to unload"; a restart is needed                                                                            |

The coordinator raises nothing of its own: there is no `UpdateFailed` case, since the purge is in memory and cannot fail for a reason the user could act on other than a hand-edited file.

No `HomeAssistantError` of our own: nothing in the actions can fail for a reason other than the input (`action-exceptions`). No retry logic: a local file either loads or it does not, so `ConfigEntryNotReady` would only loop.

## 9. Concurrency and performance

Everything runs in the event loop. The handlers are callbacks with no `await`, so each call is atomic with respect to the others. The only I/O is `Store`'s, in the executor. Memory holds the whole store; each write serialises the whole file in the event loop (the default of `Store`, correct because the data is mutated there). At the scale of the first consumer (tens of keys) this is negligible; Q8 discusses limits.

The coordinator's refresh runs as a background task of the entry, but `_async_update_data` has no `await` around the purge, so it cannot interleave with an action handler either. Each state write of the enabled sensor walks the whole store once per property (count and attribute); each `set` and `delete` causes one such write. The cost grows with the number of keys, as does the attribute sent to the frontends (Q19: no cap).

## 10. Quality scale

Custom integrations are not graded; this is the checklist the design meets (target: Q12).

| Rule                                                                                                 | Tier     | Status                                                                                                                                                                          |
| ---------------------------------------------------------------------------------------------------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| action-setup                                                                                         | Bronze   | Done: actions registered in `async_setup`; entry checked in the handler                                                                                                         |
| config-flow, config-flow-test-coverage                                                               | Bronze   | Done: confirmation step; test 1. No fields, so no `data_description`                                                                                                            |
| unique-config-entry                                                                                  | Bronze   | Exempt (single config entry); enforced by `single_config_entry`                                                                                                                 |
| runtime-data                                                                                         | Bronze   | Done: the coordinator (holding the `KvStore`) in `entry.runtime_data`, typed `KvStoreConfigEntry` (2026-12-11)                                                                  |
| test-before-setup, test-before-configure                                                             | Bronze   | Exempt: pure local, nothing to test before setting up                                                                                                                           |
| dependency-transparency                                                                              | Bronze   | No requirements                                                                                                                                                                 |
| appropriate-polling                                                                                  | Bronze   | Done: 5 minutes, fixed by the user; nothing is polled, the refresh is a local purge (2026-12-11)                                                                                |
| entity-unique-id, has-entity-name                                                                    | Bronze   | Done: `<entry_id>_key_count`; `has_entity_name` with a translation key (2026-12-11)                                                                                             |
| entity-event-setup                                                                                   | Bronze   | Done: `CoordinatorEntity` subscribes in `async_added_to_hass` and unsubscribes on removal                                                                                       |
| common-modules                                                                                       | Bronze   | Done: coordinator in `coordinator.py`; no `entity.py` with a single entity class                                                                                                |
| docs-high-level-description, docs-actions, docs-installation-instructions, docs-removal-instructions | Bronze   | README: to write (actions with examples, response shapes, installation (Q1), removal and what it deletes (Q9))                                                                  |
| brands                                                                                               | Bronze   | ha-webdesigner (`docs/brand/`)                                                                                                                                                  |
| action-exceptions                                                                                    | Silver   | Done: `ServiceValidationError` for every input problem                                                                                                                          |
| config-entry-unloading                                                                               | Silver   | Done: `async_unload_entry` unloads the platform, stops the coordinator, flushes (2026-12-11)                                                                                    |
| integration-owner                                                                                    | Silver   | `codeowners`                                                                                                                                                                    |
| test-coverage                                                                                        | Silver   | 95 % floor (section 11)                                                                                                                                                         |
| entity-unavailable, log-when-unavailable                                                             | Silver   | Done by `CoordinatorEntity` and the coordinator's logging (2026-12-11)                                                                                                          |
| parallel-updates                                                                                     | Silver   | Done: `PARALLEL_UPDATES = 0` in `sensor.py` (2026-12-11)                                                                                                                        |
| reauthentication-flow, docs-\*-parameters                                                            | Silver   | Not applicable                                                                                                                                                                  |
| exception-translations                                                                               | Gold     | Done: `value_not_json` translated; the others come from `homeassistant`                                                                                                         |
| docs-known-limitations, docs-examples, docs-use-cases                                                | Gold     | README: template access, mapping-method keys, recorder caveat, crash window, backup window, sensor attribute size and visibility (Q19), polling switch stops the periodic purge |
| entity-category, entity-translations, icon-translations                                              | Gold     | Done: diagnostic; name and attribute translated (en, fr); icon in `icons.json` (2026-12-11)                                                                                     |
| entity-disabled-by-default                                                                           | Gold     | Done: disabled by default (Q20)                                                                                                                                                 |
| entity-device-class                                                                                  | Gold     | Not applicable: no device class fits a key count                                                                                                                                |
| devices                                                                                              | Gold     | Service device "KV Store" if Q23 (open) follows the recommendation                                                                                                              |
| diagnostics, reconfiguration-flow, repair-issues, discovery, dynamic-devices, stale-devices          | Gold     | Not applicable or left out (section 1)                                                                                                                                          |
| strict-typing                                                                                        | Platinum | pyright already runs in strict mode                                                                                                                                             |
| async-dependency, inject-websession                                                                  | Platinum | Not applicable                                                                                                                                                                  |

## 11. Test plan

### Client scope

Does not apply: no client package. `scripts/test` runs only the integration scope.

### Integration scope

`hass`, `hass_storage`, `MockConfigEntry`, `freezer`, all from pytest-homeassistant 2026.11.2. `hass_storage` replaces the file I/O of `Store` with a dictionary keyed by store key (`"kv_store"`), holding the decoded envelope: a test can pre-fill it (a restart) and read it back (what reached the disk). A reload (`hass.config_entries.async_reload`) runs the unload and setup paths, which is how a restart is exercised within a test. Every action is called through `hass.services.async_call(..., blocking=True)`, with `return_response=True` for `get`.

Fixture: `tests/fixtures/storage_v1.json`, a version 1 envelope as in section 5 (two namespaces, one key with `expires_at`, one without). It is also the format contract for a future migration test. A conftest fixture sets up a `MockConfigEntry` (domain `kv_store`, `data={}`) and returns it.

Six tests, each tied to a behaviour that matters:

1. `test_config_flow_single_instance`: the user step shows a form, submitting it creates an entry titled "KV Store" with empty data; a second flow aborts with `single_instance_allowed`. Why: the only way to install the integration, and the single-instance decision.
2. `test_set_get_delete`: on a fresh store, `set` two keys of a namespace; `get` one key returns `{"value": ...}`; `get` the namespace returns `{"entries": {...}}` with both; `get` of an absent key and of an unknown namespace return `{"value": None}` and `{"entries": {}}`; `delete` with a key removes only that key; `delete` without a key empties the namespace. Assert the response dictionaries exactly. Why: the public contract of the three actions and the response shapes automations depend on.
3. `test_data_survives_reload`: with `hass_storage` pre-filled from the fixture, setup serves the stored values; then `set` a key whose value is a `datetime` and reload the entry at once (before `SAVE_DELAY`): `get` returns the same ISO string before and after the reload, and `hass_storage["kv_store"]` holds the documented envelope (version 1, `namespaces`, `value` and `expires_at`) including the new key. Why: persistence is the integration's purpose; it also pins the on-disk format, the flush on unload, and the value normalisation.
4. `test_ttl_expiry` (with `freezer`): `set` a key with `ttl: 60` and another without `ttl` in the same namespace; the first is readable at 59 s; at 60 s `get` returns `None` for it and `entries` no longer lists it while the other key stays; after a later `set`, the expired key is absent from `hass_storage` once written. Why: expiry correctness, including the boundary, and the purge on write.
5. `test_set_rejects_value_not_json`: `set` with a value JSON cannot hold (for example `b"x"`) raises `ServiceValidationError` with `translation_key == "value_not_json"`, and the namespace is unchanged. Why: such a value would otherwise make every later write fail silently.
6. `test_actions_after_unload_and_remove`: after unloading the entry, `get` and `set` raise `ServiceValidationError` (the actions remain registered); after removing the entry, `"kv_store"` is gone from `hass_storage`. Why: the `action-setup` behaviour and what removal does to the user's data (Q9).

`tests/test_integration_loads.py` (seeded by the template, "edit it or delete it") is superseded by tests 1 and 3: delete it.

Not tested, on purpose: `Store`'s own behaviour (timer, final write at shutdown, corrupt file handling) and Home Assistant's response-only enforcement. They are core's code and core's tests.

### Changes for the sensor and coordinator (2026-12-11)

One test changes, one is added; the others stay as they are. Tests 3 and 6 already go through the new setup and unload paths (first refresh, platform forwarding, coordinator shutdown before the flush) without new assertions: the reload in test 3 is what would lose a change if the unload order were wrong.

- Test 4, `test_ttl_expiry` (`tests/test_storage.py`), extended at its end: `set` a key with `ttl: 60`, then, without any further action call, `freezer.tick` past its expiry and past `UPDATE_INTERVAL`, `async_fire_time_changed`, then tick `SAVE_DELAY` and fire again: the key is gone from `hass_storage["kv_store"]`. Why: the periodic purge, and that it runs while the sensor is disabled (its default), which is what the always-on listener is for (Q24, open). It also covers the "something removed" branch of `purge_expired`; every setup on an empty store covers the other branch.
- Test 7 (new), `test_sensor` (`tests/test_sensor.py`), with `entity_registry`, `freezer` (fixed time) and `init_integration`:
  1. The registry entry `sensor.kv_store_keys` (Q23, open) exists with `unique_id == f"{entry_id}_key_count"`, `entity_category is EntityCategory.DIAGNOSTIC` and `disabled_by is RegistryEntryDisabler.INTEGRATION` (Q20); with the device of Q23, its device has `entry_type is DeviceEntryType.SERVICE`.
  2. Enable it (`entity_registry.async_update_entity(..., disabled_by=None)`, then `hass.config_entries.async_reload`, rather than waiting for the automatic reload): state `"0"`, attribute `namespaces == {}`; `"namespaces" in state.state_info["unrecorded_attributes"]`, which fails if `_unrecorded_attributes` is set anywhere but on the class.
  3. `set` a key with `ttl: 60` and one without, in two namespaces: immediately (no time fired) state `"2"` and the exact attribute, an ISO UTC string for the first and `None` for the second (Q16, Q17).
  4. `delete` the permanent key: immediately state `"1"` (Q17).
  5. Tick past the expiry and `UPDATE_INTERVAL`, fire: state `"0"` (the 5-minute update, Q17).

  Why: every user-visible property of the sensor in one place, including the recorder exclusion that the user asked for. Asserting `state_info` rather than going through `recorder_mock` and the history API: the recorder's use of `state_info` is core's code (section 4.11), the class-level declaration is ours.

Not tested, on purpose: `pref_disable_polling`, the `homeassistant.update_entity` action, a failing platform unload, and a hand-edited key at the first refresh: core's behaviour or no behaviour of ours.

Coverage: the new code has two branches (`purge_expired`'s save, the `None` / timestamp conversion of the attribute), both reached by tests 4 and 7. Expected coverage stays at 100 %.

### Coverage and the "minimum of tests" goal

The six tests reach every function and every branch of the design: empty and pre-filled load (tests 2 and 3), the four outcomes of a single-key read (present, absent namespace, absent key, expired: tests 2 and 4), `ttl` given or not, `key` given or not for `get` and `delete`, the normalisation error, the two branches of the config flow step, unload and removal. Expected branch coverage is 100 %, above the 95 % floor.

No conflict between the floor and the goal of few tests, provided the code has no branch that no behaviour can reach. The design deliberately has none (no "did anything change" check, no validation of the loaded file, no defensive checks around `Store`). If the developer adds such a branch, the floor will flag it, and the right answer is usually to remove the branch rather than to add a test. Adopting optional features adds tests: the event (Q3) one assertion in test 2 with `async_capture_events`, limits (Q8) one test, French translations none.

## 12. Decisions settled with the user

### 12.1 Settled

Q1 to Q15 settled on 2026-12-10, Q16 to Q20 on 2026-12-11. The numbers are the `Q<n>` references used above; the design follows each decision. On 2026-12-11 the user also replaced the "no entities" and "no coordinator" decisions (`CLAUDE.md`, "Diagnostic sensor and coordinator"), which amends Q4.

1. **Installation mode.** HACS custom repository as the main way, manual copy documented as well.
2. **Keys of deleted containers.** Out of scope: it concerns the first consumer, an example of need to be implemented (or not) later, outside this repository. Nothing changes in the integration: `ttl` stays optional on `kv_store.set`.
3. **`kv_store_changed` event.** Not now.
4. **Expired keys.** Always filtered on read; physically removed on each write (`set`, `delete`). `get` has no side effect. Amended on 2026-12-11: also removed every 5 minutes by the coordinator and once at setup (Q18, Q25).
5. **`get` of something absent.** `{"value": null}` for an absent namespace, absent key or expired key; `{"entries": {}}` for a namespace that does not exist. No error.
6. **`delete`.** Without `key`, deletes the whole namespace. Deleting an absent key or namespace is a silent no-op.
7. **Semantics of `set`.** As Redis `SET`: replaces the value and the expiry; a `set` without `ttl` makes the key permanent; `ttl` is a whole number of seconds, at least 1.
8. **Limits.** None, documented in the README as a known limitation.
9. **Unload and removal.** Unload keeps the data (written to disk) and the actions answer "not loaded". Removal deletes `.storage/kv_store`, stated in the README's removal instructions.
10. **Translation languages.** English and French: `translations/en.json` and `translations/fr.json`.
11. **Manifest.** `integration_type: service`, `iot_class: calculated`.
12. **Quality scale target.** Silver, plus the Gold and Platinum rules that come for free (exception translations, strict typing, known limitations in the README). No `quality_scale` key in the manifest.
13. **Who may call the actions.** Anyone (`hass.services.async_register`, not the admin variant).
14. **Save delay.** 10 s, counted from the last change (`async_delay_save` debounces).
15. **File permissions.** `private=True`: `.storage/kv_store` is readable by Home Assistant's user only. Settled after the review.
16. **Expiry in the sensor attribute** (2026-12-11). An absolute expiry time, not remaining seconds. Its form: an ISO 8601 string in UTC, `"2026-12-11T13:05:00+00:00"` (section 4.11). A key without `ttl` appears with `null` (`None`): proposal of the design, which the user may still change (alternative: the key listed with no expiry field at all, which only the list shape of Q21 (c) allows).
17. **When the sensor updates** (2026-12-11). Right after each `set`, right after each `delete`, and every 5 minutes with the purge. Implemented with `async_update_listeners`, which does not delay the purge (section 4.3).
18. **Purge on write** (2026-12-11). Kept, in addition to the periodic purge.
19. **Size of the sensor attribute** (2026-12-11). No cap on the number of listed keys; documented in the README as a known limitation (the attribute is in the state machine and sent to every frontend on each change).
20. **Sensor enabled or not** (2026-12-11). Disabled by default (`_attr_entity_registry_enabled_default = False`). Consequence: the periodic purge needs a listener of its own (Q24).

### 12.2 Open questions (2026-12-11)

The design follows each recommendation, marked "(Q<n>, open)", until the user answers.

21. **Name and shape of the sensor attribute.** Never `keys`, `items`, `values` or `get`.
    - (a) `namespaces`: `{namespace: {key: expiry}}`, the shape of the stored data without the values. Compact; one lookup in a template: `state_attr('sensor.kv_store_keys', 'namespaces')['docker_uptime']['portainer']`.
    - (b) `expiries`, same nested shape: the name says what the leaves are, but reads oddly for keys with `null`.
    - (c) A flat list, `stored_keys: [{namespace, key, expires_at}, ...]`: easiest to iterate and sort in a Markdown card, about twice as large, a lookup needs `selectattr`.
    - In (a) and (b), a namespace or key named like a mapping method (`items`, `get`...) must be read with brackets, as in section 6.3.
    - Recommendation: (a).
22. **State class of the sensor.**
    - (a) None: history in the recorder only (10 days by default), no long-term statistics; the history graph shows the count as a timeline of values.
    - (b) `SensorStateClass.MEASUREMENT` (no unit): statistics compiled every 5 minutes and hourly, kept forever; shows a long-term trend, for example keys that never expire piling up (the deleted containers of Q2).
    - Recommendation: (a), the simplest; the trend is not asked for and can be added later without migration (the recorder starts compiling when the state class appears).
23. **Device.**
    - (a) A service device "KV Store" (`DeviceEntryType.SERVICE`, identifiers `{(DOMAIN, entry_id)}`, no manufacturer or model), as core's `uptime`. Entity name "Keys", friendly name "KV Store Keys", `sensor.kv_store_keys`. The sensor appears on a device page; meets the `devices` rule.
    - (b) No device: the entity name must then be the full name ("KV Store keys", fr "Clés de KV Store") to get the same `sensor.kv_store_keys`; the sensor is found only in the entities list and on the integration page.
    - Recommendation: (a).
24. **Purge while the sensor is disabled.** The coordinator schedules its periodic refresh only while it has listeners, and the sensor is disabled by default (Q20).
    - (a) An always-on no-op listener added at setup (`entry.async_on_unload(coordinator.async_add_listener(lambda: None))`, as core's `bsblan`): the purge runs every 5 minutes whether or not the sensor is enabled.
    - (b) No extra listener: the periodic purge runs only while the sensor is enabled; otherwise expired keys leave the file only on writes and at setup (they are never served either way).
    - Recommendation: (a), so that the 5-minute purge the user asked for actually happens by default.
25. **Purge at setup.**
    - (a) `async_config_entry_first_refresh()` in `async_setup_entry`: keys that expired during a downtime are removed at startup. Side effect: a key edited by hand without `expires_at` now makes the setup retry with back-off (section 8) instead of loading and failing every later write.
    - (b) No first refresh: the first purge happens 5 minutes after setup (or at the first write).
    - Recommendation: (a), the standard pattern, and it surfaces a broken file at setup.
26. **What the state counts.**
    - (a) The total number of live keys across all namespaces.
    - (b) The same, plus the number of namespaces as a second attribute.
    - Recommendation: (a): it is the literal request, and the attribute already gives the detail per namespace.

## 13. Deviations from Home Assistant guidance

- **No `config_entry_id` field.** The developer docs ask actions that act on a config entry to take a `config_entry_id` target, not optional. The fields are fixed by `CLAUDE.md`, and with `single_config_entry` there is exactly one possible entry, so the ambiguity the guidance prevents (a default target that changes when entries are added) cannot occur. `service.async_get_config_entry(hass, DOMAIN, None)` is Home Assistant's own helper for exactly this case. The `downloader` core integration (single instance) has no `config_entry_id` field either.
- **`async_unload_entry` returns `None`.** The page `config_entries_index.md` still shows `-> bool` for unload, but the pinned source (`config_entries._async_process_entry_method_result`, new in 2026.11.0) expects `None` from both `async_setup_entry` and `async_unload_entry` and reports a boolean. `async_setup` still returns `bool`.

## 14. Implementation choices within the fixed decisions

Not structural, listed so the user can object: `const.py` for the constants; `atomic_writes=True`; absolute expiry stored as a POSIX timestamp; the `namespaces` wrapper in the stored data; JSON normalisation of values at `set`; deep copies in `get` responses; the flush at unload; callbacks as handlers; `ServiceValidationError` for a non-JSON value rather than a schema error (so that the message is translated); the wording of the translations.

Added on 2026-12-11: the coordinator as `runtime_data` (holding the store) and `KvStoreConfigEntry` moved to `coordinator.py`; `DataUpdateCoordinator[None]` with the sensor reading the store directly; `async_update_listeners` after `set` and `delete`; a save after a periodic purge only when it removed something; the coordinator shut down before the flush at unload; `async_unload_platforms_or_raise`; ISO strings rather than `datetime` objects in the attribute; the unique id `<entry_id>_key_count` and translation key `key_count`; the entity name "Keys" / "Clés"; the icon `mdi:database`; mentioning the sensor in the config step description.
