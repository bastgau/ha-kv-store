# KV Store

Home Assistant custom integration `kv_store`: a persistent key/value store, in the manner of Redis, read and written through actions. Source of these specifications: the note "Project: KV Store" (2026-12-10).

## Origin

The project comes from one precise need: send a single notification per start of a Docker container.

- For the Portainer devices labelled `docker_low_service`, notify when a container has been running for more than 3 h, with a "Stop" button.
- One notification per start of the container. A restarted container may be notified again 3 h later.
- The date of the last notification of each container must be remembered without creating one helper per container.

Rule, for each "low" container running for at least 3 h: no stored key, notify; notification date earlier than the start, new start, notify; notification date later than the start, already notified, skip. The key is written after the notification is sent: if sending fails, nothing is written and the next pass retries.

The integration is meant to be reusable for other notifications that must be sent only once.

## Fixed decisions

- Domain `kv_store`, config flow, a single instance, one diagnostic sensor and no other entity (see "Diagnostic sensor and coordinator").
- Storage with `homeassistant.helpers.storage.Store` in `.storage/kv_store`, delayed write (`async_delay_save`). The data is included in Home Assistant backups and does not go through the recorder.
- Values are any JSON; keys are grouped by `namespace`.
- Actions:

| Action            | Fields                                                 | Response                                                         |
| ----------------- | ------------------------------------------------------ | ---------------------------------------------------------------- |
| `kv_store.set`    | `namespace`, `key`, `value`, `ttl` (seconds, optional) | none                                                             |
| `kv_store.get`    | `namespace`, `key` (optional)                          | `{value}` for one key, `{entries: {key: value}}` for a namespace |
| `kv_store.delete` | `namespace`, `key` (optional)                          | none                                                             |

- `kv_store.get` is `SupportsResponse.ONLY`. Reading a whole namespace in one call avoids one call per container.
- Response keys are English `snake_case`. Never name a key `items`, `keys`, `values` or `get`: in Jinja, `response.items` returns the dictionary method, not the value.
- Accepted limit: a template cannot read the store directly. `kv_store.get` must be called first, with `response_variable`.
- Optional: a `kv_store_changed` event on each write, and the purge of expired keys at startup and on read.

## What does not apply from the template defaults

There is no external service: no client package (`client_package` is empty), no polling of a source, no `iot_class` tied to a remote source. The agents' defaults about the client boundary and persisting the last fetched data do not apply as written: here the `Store` holds the data itself. The coordinator below is internal housekeeping, not a fetch.

## Diagnostic sensor and coordinator (asked by the user on 2026-12-11)

- A diagnostic sensor (entity category diagnostic) whose state is the number of keys, with an attribute listing the keys and their ttl. That attribute is not recorded by the recorder.
- A `DataUpdateCoordinator` whose role is to purge the keys whose ttl has expired, every 5 minutes.
- This replaces the earlier "no entities" and "no coordinator" decisions, and changes when expired keys are purged (Q4 of `docs/architecture.md`).

## First consumer (outside this repository)

Two Home Assistant automations, written in the instance, not in this repository: `notification_docker_low_running_3h` (every 5 min, `kv_store.get` on namespace `docker_uptime`, notify, then `kv_store.set` with the container name as key and `now().isoformat()` as value) and `notification_action_docker_low_stop_container` (the "Stop" button). They show the expected use: one `get` of a whole namespace, then one `set` per notified container.

## Settled decisions

The open points of the design were settled with the user on 2026-12-10: see section 12 of `docs/architecture.md`. The first consumer above is context only: an example of need, to be implemented (or not) later, outside this repository. Anything that neither the specifications nor that section settles goes to the user, not decided silently.

## Tests

Few tests, chosen for relevance rather than quantity: each one checks a behaviour that matters (actions, persistence, expiry, setup). No test written only to raise coverage. The coverage floor is `coverage_fail_under` in `.copier-answers.yml`.

## Approach

- Read existing files before writing. Don't re-read unless changed.
- Thorough in reasoning, concise in output.
- Skip files over 100KB unless required.
- No sycophantic openers or closing fluff.
- No emojis or em-dashes.
- Do not guess APIs, versions, flags, commit SHAs, or package names. Verify by reading code or docs before asserting.

## Output

- Return code first. Explanation after, only if non-obvious.
- No inline prose. Use comments sparingly - only where logic is unclear.
- No boilerplate unless explicitly requested.

## Code Rules

- Simplest working solution. No over-engineering.
- No abstractions for single-use operations.
- No speculative features or "you might also want..."
- Read the file before modifying it. Never edit blind.
- No docstrings or type annotations on code not being changed.
- No error handling for scenarios that cannot happen.
- Three similar lines is better than a premature abstraction.

## Review Rules

- State the bug. Show the fix. Stop.
- No suggestions beyond the scope of the review.
- No compliments on the code before or after the review.

## Debugging Rules

- Never speculate about a bug without reading the relevant code first.
- State what you found, where, and the fix. One pass.
- If cause is unclear: say so. Do not guess.

## Simple Formatting

- No em dashes, smart quotes, or decorative Unicode symbols.
- Plain hyphens and straight quotes only.
- Natural language characters (accented letters, CJK, etc.) are fine when the content requires them.
- Code output must be copy-paste safe.
