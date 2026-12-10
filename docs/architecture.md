# KV Store: architecture

Design of the `kv_store` custom integration, for the ha-developer and ha-test-writer agents. It covers the whole integration: there is no separate `docs/design/` note because the integration is a single feature of modest size.

- Pinned Home Assistant: 2026.11.2 (`pyproject.toml`); minimum supported: 2026.11.0 (`.copier-answers.yml`, `hacs.json`).
- Checked against: the pinned source (`helpers/storage.py`, `core.py`, `config_entries.py`, `helpers/service.py`, `helpers/json.py`, `helpers/selector.py`, `setup.py`), hassfest at tag 2026.11.2 (`manifest.py`, `services.py`, `translations.py`, `config_schema.py`), and the developer docs (`dev_101_services.md`, `config_entries_index.md`, `creating_integration_manifest.md`, quality scale rules, blog posts of 2026-09-28 and 2026-09-30).
- Where this design depends on an open question (section 12), it follows the recommended option and says so with "(Q<n>)". Another answer changes only the parts named in that question.

## 1. Goal and scope

A persistent key/value store, in the manner of Redis, that automations read and write through actions. Keys are grouped by namespace; values are any JSON. The first consumer remembers, per Docker container, when it was last notified (see `CLAUDE.md`, "Origin").

In scope:

- A config flow with a single confirmation step; one config entry at most.
- Three actions: `kv_store.set`, `kv_store.get` (response only), `kv_store.delete`.
- Persistence in `.storage/kv_store` through `homeassistant.helpers.storage.Store`, with delayed writes.
- Per-key expiry (`ttl`), computed from a stored absolute time, with no timer.
- Translations of every user-facing string, action icons.
- The integration tests (section 11).

Out of scope, and why:

- Entities of any kind: fixed decision ("no entities").
- Reading the store from a template: accepted limit in `CLAUDE.md`; `kv_store.get` with `response_variable` is the way.
- The `kv_store_changed` event: optional in `CLAUDE.md`, recommended out for now (Q3).
- Listing namespaces, reading several keys in one call, returning a key's remaining time to live, atomic operations such as increment or append: not in the specification, and the first consumer does not need them.
- Diagnostics: they would only dump the user's own data, which the file already shows; nothing to diagnose (no connection, no device).
- A backup platform (`backup.py` with `async_pre_backup` / `async_post_backup`) that would flush pending writes before a backup: a write younger than the save delay may be missing from a backup (section 7). Cheap to add later if that matters.
- Size or count limits: recommended out for now (Q8).

## 2. What does not apply from the template defaults

`CLAUDE.md` states that there is no external service. Consequences for the sections the role definition expects:

| Template default                                                                             | Here                                                                                                                                                                                                                                                             |
| -------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Bundled client package, client boundary, client test scope                                   | Does not apply: `client_package` is empty, nothing is called over the network. `scripts/test` runs a single `integration` scope.                                                                                                                                 |
| `DataUpdateCoordinator`, update interval, polling                                            | Does not apply: nothing is refreshed. Data changes only when an action is called.                                                                                                                                                                                |
| Persisting the last fetched data, freshness at startup, fallback when the source fails       | Does not apply as written: the `Store` is not a cache of a remote source, it is the data itself. At startup the data is loaded, never "refreshed". Section 7 describes what a restart means here.                                                                |
| Entities, platforms, `has_entity_name`, state and attribute limits                           | Does not apply: no entities (fixed decision). Values never enter the state machine, so the 255-character state limit and attribute bloat in the recorder do not concern them. A recorder caveat remains, see section 7.                                          |
| Config entry `data` vs `options`, unique id, reauthentication, reconfiguration, options flow | Nothing to configure: `data` is `{}`, there are no options. No unique id: `single_config_entry` in the manifest enforces the single instance (the `unique-config-entry` rule exempts single-instance integrations). No credentials, so no reauthentication flow. |
| `ConfigEntryNotReady`, `UpdateFailed`, `ConfigEntryAuthFailed`                               | Not used: there is no remote source that can be temporarily unavailable. A storage file that cannot be read makes the setup fail (section 8).                                                                                                                    |

## 3. Files

```
custom_components/kv_store/
    __init__.py          setup, unload and removal of the integration and its entry
    const.py             constants
    config_flow.py       the single-step config flow
    store.py             KvStore: the data in memory and its Store
    services.py          action schemas and handlers
    manifest.json
    services.yaml
    icons.json
    translations/en.json
```

Plus `translations/fr.json` if the user wants French (Q10). No `strings.json`: Home Assistant loads a custom integration's translations from `translations/<language>.json` (`helpers/translation.py`), and hassfest validates `translations/en.json` for custom integrations (`script/hassfest/services.py`, `translations.py`). `strings.json` would only duplicate it. `[%key:...%]` references are resolved by core's build tooling only: do not use them.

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
```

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


type KvStoreConfigEntry = ConfigEntry[KvStore]


class KvStore:
    def __init__(self, hass: HomeAssistant) -> None: ...
    async def async_load(self) -> None: ...
    def get_value(self, namespace: str, key: str) -> JsonValueType: ...
    def get_entries(self, namespace: str) -> dict[str, JsonValueType]: ...
    def set_value(self, namespace: str, key: str, value: JsonValueType, ttl: int | None) -> None: ...
    def delete_key(self, namespace: str, key: str) -> None: ...
    def delete_namespace(self, namespace: str) -> None: ...
    async def async_flush(self) -> None: ...
    async def async_remove(self) -> None: ...
```

`KvStoreConfigEntry` lives here rather than in `__init__.py` so that `services.py` can import it without an import cycle.

Behaviour:

- `__init__`: creates `Store[StoredData](hass, STORAGE_VERSION, STORAGE_KEY, minor_version=STORAGE_MINOR_VERSION, atomic_writes=True)` and an empty `dict[str, dict[str, StoredEntry]]` of namespaces. `atomic_writes=True` adds an fsync before the rename, as the entity, device and area registries do: this file is the only copy of the data, and a file truncated by a power cut is moved aside by `Store` as corrupt, which would mean starting empty. Writes happen at most once per `SAVE_DELAY`, so the fsync cost is negligible.
- `async_load`: `await self._store.async_load()`; when it returns data, keep its `namespaces`. `None` (no file yet, or a corrupt file moved aside by `Store`) leaves the store empty. No validation of the loaded shape: a file edited into an invalid shape makes the setup fail without touching the file (section 8). No save at load.
- Expiry: a key is live while `expires_at is None` or `now < expires_at`, with `now = dt_util.utcnow().timestamp()`. It is expired from `expires_at` on (inclusive).
- `get_value`: the value of a live key; `None` when the namespace or the key is absent or the key has expired (Q5). Returns a deep copy (`copy.deepcopy`), so that a caller mutating the response (a Python script, another integration) cannot change the store behind its back.
- `get_entries`: `{key: value}` of the live keys of the namespace, values deep-copied; `{}` for an unknown namespace (Q5).
- `set_value`: writes `{"value": value, "expires_at": now + ttl if ttl else None}`, replacing any previous value and expiry of that key (Q7). `value` must already be normalised JSON (section 6.2: `services.py` does it).
- `delete_key`: removes the key if present; absent key or namespace is a no-op (Q6).
- `delete_namespace`: removes every key of the namespace; unknown namespace is a no-op (Q6).
- After each of the three mutations: drop expired keys and empty namespaces from the whole store, then schedule a save with `self._store.async_delay_save(self._as_stored, SAVE_DELAY)`. Always schedule, even when nothing changed: `async_delay_save` only reschedules a timer, and a "did anything change" branch buys nothing. Purging here (rather than on read or at startup) keeps `get` free of side effects and writes (Q4).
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

def _get_kv_store(call: ServiceCall) -> KvStore: ...
```

- The handlers must be `@callback` (or `async def`). A plain synchronous function would be run in the executor by `ServiceRegistry._execute_service`, mutating the store from another thread.
- `async_setup_services` registers the three actions with `hass.services.async_register`: `set` and `delete` with the default `SupportsResponse.NONE`, `get` with `SupportsResponse.ONLY` (fixed decision). Not admin-only (Q13).
- `_get_kv_store`: `service.async_get_config_entry(call.hass, DOMAIN, None).runtime_data` (from `homeassistant.helpers import service`). With `entry_id=None` this helper finds the single entry of the domain and raises a translated `ServiceValidationError` when there is none (or it is disabled) or when it is not loaded. There is no `config_entry_id` field: see section 13.
- `_async_set`: normalise `call.data[ATTR_VALUE]` (section 6.2), then `set_value(namespace, key, value, call.data.get(ATTR_TTL))`.
- `_async_get`: `{RESPONSE_VALUE: get_value(...)}` when `key` is given, else `{RESPONSE_ENTRIES: get_entries(...)}`.
- `_async_delete`: `delete_key` when `key` is given, else `delete_namespace`.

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

async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool: ...
async def async_setup_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None: ...
async def async_unload_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None: ...
async def async_remove_entry(hass: HomeAssistant, entry: KvStoreConfigEntry) -> None: ...
```

- `CONFIG_SCHEMA`: hassfest requires one when `async_setup` exists; this one logs a clear message if someone adds `kv_store:` to `configuration.yaml`.
- `async_setup`: `async_setup_services(hass)`, return `True` (`setup.py` still requires a boolean from `async_setup`). Registering here, not in `async_setup_entry`, is the `action-setup` rule: the actions exist even when the entry is not loaded, so automations validate and a call gets an explicit error.
- `async_setup_entry`: create `KvStore(hass)`, `await kv_store.async_load()`, store it in `entry.runtime_data`. Returns `None`: since 2026.11.0, `config_entries` expects `None` and raises on failure (`_async_process_entry_method_result`; a boolean is still tolerated from custom integrations but reported). The minimum version 2026.11.0 has this behaviour; 2026.10 did not.
- `async_unload_entry`: `await entry.runtime_data.async_flush()`, return `None`. No platforms to unload.
- `async_remove_entry`: `await KvStore(hass).async_remove()` (Q9). Home Assistant unloads the entry before removing it, so the flush has already run and no delayed write can recreate the file afterwards. A fresh `KvStore` is used because `runtime_data` is deleted at unload.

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
  "services": {
    "delete": { "service": "mdi:database-remove" },
    "get": { "service": "mdi:database-search" },
    "set": { "service": "mdi:database-edit" }
  }
}
```

The three icons exist in the Material Design Icons repository (checked). hassfest requires action icons from core integrations only; they are cheap and the action editor shows them.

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

The wording of the `delete` and `get` descriptions assumes the recommended answers to Q5 and Q6. A French file, if wanted (Q10), mirrors these keys.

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
- The file may still contain keys that have expired since the last write: they are never returned (filtered on read) and disappear at the next write (Q4).
- Versioning policy: an additive change that older code can ignore bumps `STORAGE_MINOR_VERSION` (`Store` accepts a different minor version of the same major version without migration). An incompatible change bumps `STORAGE_VERSION` and needs a `Store` subclass overriding `_async_migrate_func(old_major_version, old_minor_version, old_data)`; `Store` saves the migrated data itself. A file with a higher major version than the code knows (after a downgrade) raises `UnsupportedStorageVersionError` and the setup fails without touching the file.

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
2. `async_setup_entry` loads `.storage/kv_store` into a `KvStore` (`entry.runtime_data`). From here the actions work.
3. Each `set` or `delete` changes the dictionaries in memory, purges expired keys, and (re)schedules a write `SAVE_DELAY` seconds later. Several calls in a row (one per container) produce a single write.
4. `get` reads from memory only; it never writes.
5. Unload (reload, disable, or before removal): `async_unload_entry` writes the data now. The actions stay registered and answer with Home Assistant's "not loaded" error.
6. Removal: `async_remove_entry` deletes the file (Q9).

No timer and no listener of its own: the only scheduled thing is `Store`'s delayed write, which `Store` cancels or performs itself. Nothing time-dependent lives only in memory: expiry is computed from `expires_at` and the current time at each read.

### 7.2 Across a restart

- Clean stop or restart: `async_delay_save` registers a listener on `EVENT_HOMEASSISTANT_FINAL_WRITE`, so `Store` writes any pending change during shutdown. Nothing is lost.
- Crash or power cut: changes made during the last `SAVE_DELAY` seconds (10 s) are lost. For the first consumer this means at most one duplicate notification for a container notified in those 10 seconds (Q14). With `atomic_writes=True` the file is either the previous or the new version, never a truncated one.
- At startup: the file is loaded; nothing is recomputed or fetched. Keys keep their absolute expiry: a key with `ttl: 3600` set 50 minutes before a 20-minute downtime has expired when Home Assistant is back, and `get` returns `null` for it.
- Between `async_setup` and the end of `async_setup_entry` an action call fails with the "not loaded" error. In practice automations trigger after the integrations are set up; the first consumer runs on a 5-minute time pattern.
- Reload: unload writes the data immediately, then setup reads it back. This flush is required. Without it, the new `KvStore` would read the file without the changes still waiting in the old `Store` (and, after a first installation, `Store`'s preload cache would even report the file as absent, since it is only invalidated by a write), then the old `Store`'s timer would write its stale copy, and the next write of the new one would overwrite it: changes lost.
- Corrupt file (invalid JSON): `Store` renames it to `kv_store.corrupt.<time>`, logs an error and raises a critical repair issue (`storage_corruption`); the integration starts empty. No code of ours is involved.
- File in an invalid shape (edited by hand) or from a newer major version: the setup fails (section 8); the file is left untouched for the user to fix or restore.
- Backups: `.storage/kv_store` is part of every Home Assistant backup, as it is on disk at that moment; a change younger than `SAVE_DELAY` may be missing (no backup platform, section 1). Restoring a backup restores the store as it was then.

### 7.3 Recorder

The data does not go through the recorder: no entity, no state. One caveat, inherent to Home Assistant and not specific to this integration: every action call fires a `call_service` event whose data includes the call's fields, and the recorder stores all events not excluded in its configuration. Each `kv_store.set` therefore leaves its `namespace`, `key`, `value` and `ttl` in the recorder's `events` table until purged. To avoid it, exclude the `call_service` event type in the recorder configuration (this excludes every action call, not only these). This also argues against putting values in a `kv_store_changed` event (Q3).

## 8. Errors

| Case                                                                                    | Where                                                          | Exception                                                                              | What the user sees                                                                         |
| --------------------------------------------------------------------------------------- | -------------------------------------------------------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| Missing field, unknown field, empty `namespace` or `key`, `ttl` below 1 or not a number | Schema, before the handler (`ServiceRegistry`)                 | `probatio.Invalid`                                                                     | The action fails with the validation message (automation trace, UI toast)                  |
| `kv_store.get` called without a response variable                                       | Home Assistant core                                            | `ServiceValidationError` (`homeassistant`, `service_lacks_response_request`)           | "The action requires responses and must be called with return_response=True."              |
| No config entry, or entry disabled                                                      | `service.async_get_config_entry`                               | `ServiceValidationError` (`homeassistant`, `service_found_no_config_entry_for_domain`) | "Could not find config entry for integration kv_store."                                    |
| Entry not loaded (failed setup, unloaded)                                               | `service.async_get_config_entry`                               | `ServiceValidationError` (`homeassistant`, `service_config_entry_not_loaded`)          | "Config entry KV Store for integration kv_store is not loaded."                            |
| `value` cannot be stored as JSON                                                        | `_async_set`                                                   | `ServiceValidationError` (`kv_store`, `value_not_json`)                                | "The value for key ... in namespace ... cannot be stored: it is not a JSON value."         |
| `get` of an absent or expired key, unknown namespace                                    | none                                                           | none (Q5)                                                                              | `value: null` / `entries: {}`                                                              |
| `delete` of an absent key or namespace                                                  | none                                                           | none (Q6)                                                                              | nothing                                                                                    |
| Second config flow                                                                      | Flow manager                                                   | abort `single_instance_allowed` (`homeassistant` translations)                         | "Already configured. Only a single configuration is possible."                             |
| Storage file unreadable (permissions), invalid shape, newer major version               | `async_setup_entry` (`Store.async_load`, `KvStore.async_load`) | propagates (`HomeAssistantError`, `KeyError`, `UnsupportedStorageVersionError`)        | Entry in "Failed to set up", error in the log; actions answer "not loaded"; file untouched |
| Corrupt JSON file                                                                       | `Store`                                                        | none raised: file moved aside, repair issue, empty store                               | Critical repair issue from Home Assistant                                                  |
| A delayed write fails (disk full, permissions)                                          | `Store`                                                        | none raised: logged by `Store` ("Error writing config for kv_store")                   | Log error; the data stays in memory and the next write retries                             |

No `HomeAssistantError` of our own: nothing in the actions can fail for a reason other than the input (`action-exceptions`). No retry logic: a local file either loads or it does not, so `ConfigEntryNotReady` would only loop.

## 9. Concurrency and performance

Everything runs in the event loop. The handlers are callbacks with no `await`, so each call is atomic with respect to the others. The only I/O is `Store`'s, in the executor. Memory holds the whole store; each write serialises the whole file in the event loop (the default of `Store`, correct because the data is mutated there). At the scale of the first consumer (tens of keys) this is negligible; Q8 discusses limits.

## 10. Quality scale

Custom integrations are not graded; this is the checklist the design meets (target: Q12).

| Rule                                                                                                  | Tier     | Status                                                                                                         |
| ----------------------------------------------------------------------------------------------------- | -------- | -------------------------------------------------------------------------------------------------------------- |
| action-setup                                                                                          | Bronze   | Done: actions registered in `async_setup`; entry checked in the handler                                        |
| config-flow, config-flow-test-coverage                                                                | Bronze   | Done: confirmation step; test 1. No fields, so no `data_description`                                           |
| unique-config-entry                                                                                   | Bronze   | Exempt (single config entry); enforced by `single_config_entry`                                                |
| runtime-data                                                                                          | Bronze   | Done: `KvStore` in `entry.runtime_data`                                                                        |
| test-before-setup, test-before-configure                                                              | Bronze   | Exempt: pure local, nothing to test before setting up                                                          |
| dependency-transparency                                                                               | Bronze   | No requirements                                                                                                |
| appropriate-polling, entity-\*, has-entity-name                                                       | Bronze   | Not applicable (no polling, no entities)                                                                       |
| docs-high-level-description, docs-actions, docs-installation-instructions, docs-removal-instructions  | Bronze   | README: to write (actions with examples, response shapes, installation (Q1), removal and what it deletes (Q9)) |
| brands                                                                                                | Bronze   | ha-webdesigner (`docs/brand/`)                                                                                 |
| action-exceptions                                                                                     | Silver   | Done: `ServiceValidationError` for every input problem                                                         |
| config-entry-unloading                                                                                | Silver   | Done: `async_unload_entry` flushes                                                                             |
| integration-owner                                                                                     | Silver   | `codeowners`                                                                                                   |
| test-coverage                                                                                         | Silver   | 95 % floor (section 11)                                                                                        |
| entity-unavailable, log-when-unavailable, parallel-updates, reauthentication-flow, docs-\*-parameters | Silver   | Not applicable                                                                                                 |
| exception-translations                                                                                | Gold     | Done: `value_not_json` translated; the others come from `homeassistant`                                        |
| docs-known-limitations, docs-examples, docs-use-cases                                                 | Gold     | README: template access, mapping-method keys, recorder caveat, crash window, backup window                     |
| diagnostics, reconfiguration-flow, repair-issues, icon-translations, devices, discovery               | Gold     | Not applicable or left out (section 1); icon-translations concerns entities only                               |
| strict-typing                                                                                         | Platinum | pyright already runs in strict mode                                                                            |
| async-dependency, inject-websession                                                                   | Platinum | Not applicable                                                                                                 |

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

### Coverage and the "minimum of tests" goal

The six tests reach every function and every branch of the design: empty and pre-filled load (tests 2 and 3), the four outcomes of a single-key read (present, absent namespace, absent key, expired: tests 2 and 4), `ttl` given or not, `key` given or not for `get` and `delete`, the normalisation error, the two branches of the config flow step, unload and removal. Expected branch coverage is 100 %, above the 95 % floor.

No conflict between the floor and the goal of few tests, provided the code has no branch that no behaviour can reach. The design deliberately has none (no "did anything change" check, no validation of the loaded file, no defensive checks around `Store`). If the developer adds such a branch, the floor will flag it, and the right answer is usually to remove the branch rather than to add a test. Adopting optional features adds tests: the event (Q3) one assertion in test 2 with `async_capture_events`, limits (Q8) one test, French translations none.

## 12. Open questions for the user

Each has a recommendation; the design above follows it.

1. **Installation mode.** (a) HACS custom repository; (b) manual copy only; (c) both. The repository is already set up for HACS (`hacs.json` with `zip_release`, the release and HACS validation workflows, README badges). Recommendation: (c), HACS as the main way, manual copy documented as today. No impact on the code.

2. **Keys of deleted containers** (first consumer). (a) `ttl` on each `set`: the key expires even if the container still runs from the same start, so a container running longer than the `ttl` is notified again once per `ttl` period; (b) purge in the consumer automation: after its `get`, delete the keys whose container is not running any more (harmless for a container that is only stopped: its next start is newer than any stored date, so it is notified anyway); (c) nothing: stale keys cost a few bytes each; an occasional manual `kv_store.delete` of a key. Recommendation: (b), no `ttl`; the integration needs nothing more than `delete` with a key. This is consumer-side, outside this repository.

3. **`kv_store_changed` event.** (a) Not now; (b) fire it on each `set` and `delete` with `{namespace, key, operation}` (`key` null for a whole namespace, `operation` `set` or `delete`), without the value (events are recorded, section 7.3), and without events for expiry (there is no timer to notice it). Recommendation: (a): no consumer needs it, and each write would add a row to the recorder. Easy to add later.

4. **Expired keys.** Filtering on read is part of what `ttl` means and is in the design whatever the answer. The question is when they are physically removed: (a) at startup and on read, as `CLAUDE.md` suggests: a `get` then causes a write, and every startup with an expired key too; (b) on each write (`set`, `delete`) only: `get` stays free of side effects, no extra writes, the file is cleaned at the next write; (c) a periodic timer: adds a timer for no visible gain. Recommendation: (b). Expired keys are never visible either way.

5. **`get` of something absent.** For one key (absent namespace, absent key, or expired): (a) `{"value": null}`; (b) raise `ServiceValidationError` (an automation stops unless `continue_on_error`); (c) `{"value": null, "found": false}` and `found: true` otherwise. For a whole namespace that does not exist: (a) `{"entries": {}}`; (b) an error. Recommendation: (a) for both: simple in templates (`is none`), matches the fixed response shapes. Its cost: a stored `null` and an absent key look the same, which no known use needs to tell apart; (c) is the answer if it ever matters.

6. **`delete` without `key`, and deleting what does not exist.** (a) Without `key`, delete the whole namespace; deleting an absent key or namespace is a silent no-op (as Redis `DEL`); (b) same, but an absent key or namespace raises `ServiceValidationError`; (c) `key` required, no namespace deletion. Recommendation: (a). `CLAUDE.md` makes `key` optional for `delete`, and a namespace-wide delete is the manual purge of Q2 (c).

7. **Semantics of `set`.** (a) As Redis `SET`: replaces the value and the expiry; a `set` without `ttl` makes the key permanent again; `ttl` is a whole number of seconds, at least 1; (b) a `set` without `ttl` keeps the existing expiry. Recommendation: (a): predictable, and "in the manner of Redis" as `CLAUDE.md` says.

8. **Limits.** (a) None for now, documented as a known limitation (the whole store is kept in memory, rewritten in full at each write, and a whole-namespace response is copied into automation traces); (b) a maximum serialised size per value (for example 16 KiB) and/or a maximum number of keys per namespace and/or a maximum length for namespaces and keys (for example 255), each rejected with a translated `ServiceValidationError`. Recommendation: (a) for a single-user instance with its own automations; (b) costs a few lines and one test per limit.

9. **Unload and removal.** Unload (reload, disable): the data is written to disk and kept, the actions answer "not loaded"; this follows from `action-setup` and from not losing data, and is in the design. Removal: (a) delete `.storage/kv_store` (gone for good, except in backups); (b) keep it, so that adding the integration again finds the old data (an orphan file if never added again). Recommendation: (a), the usual Home Assistant behaviour, stated in the README's removal instructions.

10. **Translation languages.** (a) English only; (b) English and French. Recommendation: (b) if the Home Assistant instance runs in French (the config flow text and the action editor would then be in French); otherwise (a). One file, no code.

11. **Manifest `integration_type` and `iot_class`.** `integration_type`: (a) `service` ("provides a single service", as `backup` and `downloader`); (b) `helper` (meant for integrations that provide entities to help automations, shown among the helpers: none here); (c) omitted, which means `hub`. `iot_class` (required by hassfest): (a) `calculated` ("does not handle communication on its own, but provides a calculated result", as `backup`, `jewish_calendar`); (b) `local_push`. Recommendation: `service` and `calculated`.

12. **Quality scale target.** (a) Bronze; (b) Silver; (c) Gold. Recommendation: (b) Silver, plus the Gold and Platinum rules that come for free (exception translations, strict typing, known limitations in the README): every applicable Silver rule is already met by this design. Gold mostly adds README sections. No `quality_scale` key in the manifest: it is meaningful for core integrations.

13. **Who may call the actions.** (a) Anyone, as most actions (`input_text.set_value`, scripts); (b) administrators only (`service.async_register_admin_service`; automations, which run without a user, are unaffected; non-admin users of the frontend or the API would be refused). Recommendation: (a), unless the store is meant to hold something non-admin users must not read or change.

14. **Save delay.** (a) 10 s, as the registries and collections of core; (b) 1 to 2 s; (c) 0 (a write per change, still asynchronous). It is the window in which a crash loses changes (at most one duplicate notification per container for the first consumer), and in which a backup may miss a change. A clean restart never loses anything. Recommendation: (a).

## 13. Deviations from Home Assistant guidance

- **No `config_entry_id` field.** The developer docs ask actions that act on a config entry to take a `config_entry_id` target, not optional. The fields are fixed by `CLAUDE.md`, and with `single_config_entry` there is exactly one possible entry, so the ambiguity the guidance prevents (a default target that changes when entries are added) cannot occur. `service.async_get_config_entry(hass, DOMAIN, None)` is Home Assistant's own helper for exactly this case. The `downloader` core integration (single instance) has no `config_entry_id` field either.
- **`async_unload_entry` returns `None`.** The page `config_entries_index.md` still shows `-> bool` for unload, but the pinned source (`config_entries._async_process_entry_method_result`, new in 2026.11.0) expects `None` from both `async_setup_entry` and `async_unload_entry` and reports a boolean. `async_setup` still returns `bool`.

## 14. Implementation choices within the fixed decisions

Not structural, listed so the user can object: `const.py` for the constants; `atomic_writes=True`; absolute expiry stored as a POSIX timestamp; the `namespaces` wrapper in the stored data; JSON normalisation of values at `set`; deep copies in `get` responses; the flush at unload; callbacks as handlers; `ServiceValidationError` for a non-JSON value rather than a schema error (so that the message is translated); the wording of the translations.
