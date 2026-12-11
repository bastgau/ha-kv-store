"""The data of the KV Store integration, in memory and in .storage/kv_store."""

import copy
from typing import TypedDict

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.json import JsonValueType

from .const import SAVE_DELAY, STORAGE_KEY, STORAGE_MINOR_VERSION, STORAGE_VERSION


class StoredEntry(TypedDict):
    """One key as persisted.

    Attributes:
        value (JsonValueType): The value of the key.
        expires_at (float | None): When the key expires, as a POSIX timestamp in seconds (UTC); None if it never does.

    """

    value: JsonValueType
    expires_at: float | None


class StoredData(TypedDict):
    """The data part of the storage envelope.

    Attributes:
        namespaces (dict[str, dict[str, StoredEntry]]): The keys of each namespace.

    """

    namespaces: dict[str, dict[str, StoredEntry]]


def _is_live(entry: StoredEntry, now: float) -> bool:
    """Tell whether a key has not expired.

    Args:
        entry (StoredEntry): The key as stored.
        now (float): The current time, as a POSIX timestamp in seconds.

    Returns:
        bool: True if the key never expires or expires after now.

    """
    return entry["expires_at"] is None or now < entry["expires_at"]


class KvStore:
    """The keys of every namespace, kept in memory and persisted with a delayed write.

    Attributes:
        _store (Store[StoredData]): The storage file .storage/kv_store.
        _namespaces (dict[str, dict[str, StoredEntry]]): The keys of each namespace.

    """

    def __init__(self, hass: HomeAssistant) -> None:
        """Create an empty store.

        Args:
            hass (HomeAssistant): The Home Assistant instance.

        """
        self._store: Store[StoredData] = Store(
            hass,
            STORAGE_VERSION,
            STORAGE_KEY,
            minor_version=STORAGE_MINOR_VERSION,
            atomic_writes=True,
            private=True,
        )
        self._namespaces: dict[str, dict[str, StoredEntry]] = {}

    async def async_load(self) -> None:
        """Load the keys from the storage file, if there is one."""
        if (data := await self._store.async_load()) is not None:
            self._namespaces = data["namespaces"]

    def get_value(self, namespace: str, key: str) -> JsonValueType:
        """Read one key.

        Args:
            namespace (str): The namespace of the key.
            key (str): The key to read.

        Returns:
            JsonValueType: A copy of the value, or None if the key is absent or has expired.

        """
        entry = self._namespaces.get(namespace, {}).get(key)
        if entry is None or not _is_live(entry, dt_util.utcnow().timestamp()):
            return None
        return copy.deepcopy(entry["value"])

    def get_entries(self, namespace: str) -> dict[str, JsonValueType]:
        """Read every key of a namespace.

        Args:
            namespace (str): The namespace to read.

        Returns:
            dict[str, JsonValueType]: A copy of the value of each key that has not expired.

        """
        now = dt_util.utcnow().timestamp()
        return {
            key: copy.deepcopy(entry["value"])
            for key, entry in self._namespaces.get(namespace, {}).items()
            if _is_live(entry, now)
        }

    def get_expiries(self) -> dict[str, dict[str, float | None]]:
        """List when each key that has not expired will expire, without reading the values.

        Returns:
            dict[str, dict[str, float | None]]: By namespace, the POSIX expiry time of each live key, or None.

        """
        now = dt_util.utcnow().timestamp()
        expiries = {
            namespace: {key: entry["expires_at"] for key, entry in entries.items() if _is_live(entry, now)}
            for namespace, entries in self._namespaces.items()
        }
        return {namespace: keys for namespace, keys in expiries.items() if keys}

    def set_value(self, namespace: str, key: str, value: JsonValueType, ttl: int | None) -> None:
        """Write one key, replacing its previous value and expiry.

        Args:
            namespace (str): The namespace of the key.
            key (str): The key to write.
            value (JsonValueType): The value, already normalised to JSON.
            ttl (int | None): Number of seconds after which the key expires; None if it never does.

        """
        now = dt_util.utcnow().timestamp()
        self._namespaces.setdefault(namespace, {})[key] = {
            "value": value,
            "expires_at": now + ttl if ttl else None,
        }
        self._purge_and_schedule_save()

    def delete_key(self, namespace: str, key: str) -> None:
        """Delete one key; nothing happens if it is absent.

        Args:
            namespace (str): The namespace of the key.
            key (str): The key to delete.

        """
        self._namespaces.get(namespace, {}).pop(key, None)
        self._purge_and_schedule_save()

    def delete_namespace(self, namespace: str) -> None:
        """Delete every key of a namespace; nothing happens if it is absent.

        Args:
            namespace (str): The namespace to delete.

        """
        self._namespaces.pop(namespace, None)
        self._purge_and_schedule_save()

    def purge_expired(self) -> None:
        """Drop expired keys and empty namespaces, and schedule a delayed write only if any was dropped."""
        if self._purge():
            self._store.async_delay_save(self._as_stored, SAVE_DELAY)

    async def async_flush(self) -> None:
        """Write the keys now, replacing any pending delayed write."""
        await self._store.async_save(self._as_stored())

    async def async_remove(self) -> None:
        """Delete the storage file and cancel any pending write."""
        await self._store.async_remove()

    def _purge(self) -> bool:
        """Drop expired keys and empty namespaces.

        Returns:
            bool: True if a key or a namespace was dropped.

        """
        now = dt_util.utcnow().timestamp()
        live_namespaces = {
            namespace: {key: entry for key, entry in entries.items() if _is_live(entry, now)}
            for namespace, entries in self._namespaces.items()
        }
        purged = {namespace: entries for namespace, entries in live_namespaces.items() if entries}
        removed = purged != self._namespaces
        self._namespaces = purged
        return removed

    def _purge_and_schedule_save(self) -> None:
        """Drop expired keys and empty namespaces, then schedule a delayed write."""
        self._purge()
        self._store.async_delay_save(self._as_stored, SAVE_DELAY)

    def _as_stored(self) -> StoredData:
        """Build the data to persist.

        Returns:
            StoredData: The keys of every namespace.

        """
        return {"namespaces": self._namespaces}
