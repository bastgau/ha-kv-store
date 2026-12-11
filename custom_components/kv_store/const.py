"""Constants of the KV Store integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "kv_store"
TITLE: Final = "KV Store"

STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1
STORAGE_MINOR_VERSION: Final = 1
SAVE_DELAY: Final = 10  # seconds

SERVICE_SET: Final = "set"
SERVICE_GET: Final = "get"
SERVICE_DELETE: Final = "delete"

ATTR_NAMESPACE: Final = "namespace"
ATTR_KEY: Final = "key"
ATTR_VALUE: Final = "value"
ATTR_TTL: Final = "ttl"

RESPONSE_VALUE: Final = "value"
RESPONSE_ENTRIES: Final = "entries"

UPDATE_INTERVAL: Final = timedelta(minutes=5)
ATTR_NAMESPACES: Final = "namespaces"
