"""In-memory, stateful storage for resource records."""

from __future__ import annotations

import copy
import threading
from typing import Any

from api_mock_ai.generate import SeedData, next_id, now_iso, recompute_totals
from api_mock_ai.generate.faker_gen import FakerGenerator
from api_mock_ai.spec.model import ApiModel, Resource
from api_mock_ai.spec.schema import flatten

TIMESTAMP_CREATED = ("createdAt", "created_at", "created", "dateCreated", "date_created")
TIMESTAMP_UPDATED = ("updatedAt", "updated_at", "modifiedAt", "modified_at", "lastModified")


class Store:
    """Holds every record of every resource. Changes live until reset or restart."""

    def __init__(self, api: ApiModel, seed: SeedData, faker: FakerGenerator) -> None:
        self.api = api
        self.faker = faker
        self._seed = copy.deepcopy(seed)
        self._data: SeedData = copy.deepcopy(seed)
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ queries

    def list(self, resource: Resource, parent_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            return [
                copy.deepcopy(entry["data"])
                for entry in self._entries(resource)
                if parent_id is None or entry["parent"] == parent_id
            ]

    def get(
        self, resource: Resource, record_id: str, parent_id: str | None = None
    ) -> dict[str, Any] | None:
        with self._lock:
            entry = self._find(resource, record_id, parent_id)
            return copy.deepcopy(entry["data"]) if entry else None

    def first_entry(self, resource: Resource) -> dict[str, Any] | None:
        """The first stored entry (``data`` + ``parent``), used for documentation examples."""
        with self._lock:
            entries = self._entries(resource)
            return copy.deepcopy(entries[0]) if entries else None

    def exists(self, resource: Resource, record_id: str) -> bool:
        with self._lock:
            return self._find(resource, record_id, None) is not None

    # ------------------------------------------------------------------ changes

    def create(
        self,
        resource: Resource,
        body: dict[str, Any],
        parent_id: str | None = None,
        request_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            entries = self._entries(resource)
            record = copy.deepcopy(body)
            existing = [entry["data"].get(resource.id_field) for entry in entries]
            record[resource.id_field] = next_id(resource, existing, self.faker)
            self._fill_server_fields(resource, record, request_schema)
            recompute_totals(record)
            entries.append({"data": record, "parent": parent_id})
            return copy.deepcopy(record)

    def update(
        self,
        resource: Resource,
        record_id: str,
        body: dict[str, Any],
        parent_id: str | None = None,
        *,
        partial: bool,
    ) -> dict[str, Any] | None:
        with self._lock:
            entry = self._find(resource, record_id, parent_id)
            if entry is None:
                return None
            current = entry["data"]
            if partial:
                updated = {**current, **copy.deepcopy(body)}
            else:
                updated = copy.deepcopy(body)
                # PUT replaces the record but keeps fields the client cannot set.
                for name in (resource.id_field, *TIMESTAMP_CREATED):
                    if name in current:
                        updated[name] = current[name]
            updated[resource.id_field] = current[resource.id_field]
            for name in TIMESTAMP_UPDATED:
                if name in (resource.schema.get("properties") or {}):
                    updated[name] = now_iso()
            entry["data"] = updated
            return copy.deepcopy(updated)

    def delete(self, resource: Resource, record_id: str, parent_id: str | None = None) -> bool:
        with self._lock:
            entry = self._find(resource, record_id, parent_id)
            if entry is None:
                return False
            self._entries(resource).remove(entry)
            self._delete_children(resource, str(entry["data"].get(resource.id_field)))
            return True

    def reset(self) -> None:
        """Throw away all changes and go back to the generated seed data."""
        with self._lock:
            self._data = copy.deepcopy(self._seed)

    def seed_view(self) -> dict[str, list[dict[str, Any]]]:
        """A copy of all entries in seed format (``data`` + ``parent``)."""
        with self._lock:
            return copy.deepcopy(self._data)

    def snapshot(self) -> dict[str, list[dict[str, Any]]]:
        """All current records, grouped by resource key (for the admin API)."""
        with self._lock:
            return {
                key: [copy.deepcopy(entry["data"]) for entry in entries]
                for key, entries in self._data.items()
            }

    # ------------------------------------------------------------------ internals

    def _entries(self, resource: Resource) -> list[dict[str, Any]]:
        return self._data.setdefault(resource.key, [])

    def _find(
        self, resource: Resource, record_id: str, parent_id: str | None
    ) -> dict[str, Any] | None:
        for entry in self._entries(resource):
            if str(entry["data"].get(resource.id_field)) != str(record_id):
                continue
            if parent_id is not None and entry["parent"] != parent_id:
                continue
            return entry
        return None

    def _delete_children(self, resource: Resource, record_id: str) -> None:
        """Deleting a user also deletes the user's orders (and their children)."""
        for child in self.api.resources.values():
            if child.parent is not resource:
                continue
            entries = self._entries(child)
            removed = [entry for entry in entries if entry["parent"] == record_id]
            entries[:] = [entry for entry in entries if entry["parent"] != record_id]
            for entry in removed:
                self._delete_children(child, str(entry["data"].get(child.id_field)))

    def _fill_server_fields(
        self,
        resource: Resource,
        record: dict[str, Any],
        request_schema: dict[str, Any] | None = None,
    ) -> None:
        """Add the fields a server would set: timestamps, ``readOnly`` fields, and fields
        the request can't contain at all (``POST /transfers`` takes an amount but the
        stored transaction also has a status and a reference)."""
        properties: dict[str, Any] = resource.schema.get("properties") or {}
        sendable = set((flatten(request_schema).get("properties") or {}) if request_schema else ())
        generated: dict[str, Any] | None = None
        for name, schema in properties.items():
            if name in record or not isinstance(schema, dict):
                continue
            if name in TIMESTAMP_CREATED or name in TIMESTAMP_UPDATED:
                record[name] = now_iso()
            elif schema.get("readOnly") or (request_schema is not None and name not in sendable):
                if generated is None:  # one coherent record, e.g. type matches narration
                    generated = self.faker.generate(resource.schema, hint=resource.name)
                if name in generated:
                    record[name] = generated[name]
