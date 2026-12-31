from __future__ import annotations

import json
import re
from typing import Any

from ..util import canonical_json, sha256_text, utc_now
from .contracts.knowledge import Fact, FactSource, FactStatus

FACT_SOURCE_NAMES = ("common.json", "sales.json", "development.json", "situational_skills.json")
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def source_id_of_name(name: str) -> str:
    """A fact source's stable identity, independent of its storage format."""
    return name.rsplit(".", 1)[0]


def _hashable_fact(fact: Fact) -> dict[str, Any]:
    """A fact's hashed form, with `source_file` normalized to its stable id.

    `source_file` carries the storage filename (extension included), so
    hashing it verbatim would make `version`/`lifecycle_version` move with a
    storage-format change alone. The source a fact belongs to is still
    represented - a real move between sources still changes the hash - only
    the on-disk format is excluded.
    """
    payload = fact.model_dump(mode="json")
    source_file = payload.get("source_file")
    if source_file:
        directory, _, name = source_file.rpartition("/")
        payload["source_file"] = (
            f"{directory}/{source_id_of_name(name)}" if directory else source_id_of_name(name)
        )
    return payload


class FactStoreError(ValueError):
    pass


class FactStore:
    """Every fact the repository knows, at every lifecycle status.

    `version` covers only the facts that are not deleted and the source versions that
    declare them: it identifies the surface a CV may actually be built from.
    `lifecycle_version` covers every fact at every status and is what the lifecycle
    audit trail records.
    """

    def __init__(self, facts: dict[str, Fact], source_versions: dict[str, str]):
        self.facts = facts
        self.source_versions = source_versions
        canonical = [
            facts[key] for key in sorted(facts) if facts[key].status is FactStatus.CANONICAL
        ]
        self.version = sha256_text(
            canonical_json(
                {
                    "sources": source_versions,
                    "facts": [_hashable_fact(fact) for fact in canonical],
                }
            )
        )
        self.lifecycle_version = sha256_text(
            canonical_json(
                {
                    "sources": source_versions,
                    "facts": [_hashable_fact(facts[key]) for key in sorted(facts)],
                }
            )
        )

    @classmethod
    def from_sources(cls, sources: dict[str, FactSource]) -> FactStore:
        """Build the store from already-parsed sources, keyed by file name.

        Reading those files is the storage adapter's job. This stays a pure
        assembly of what a fact source means: one canonical location per fact,
        and every declared source present.
        """
        missing = [name for name in FACT_SOURCE_NAMES if name not in sources]
        if missing:
            raise FactStoreError(f"missing canonical fact sources: {', '.join(missing)}")
        facts: dict[str, Fact] = {}
        versions: dict[str, str] = {}
        for name in FACT_SOURCE_NAMES:
            source = sources[name]
            # Keyed by the source's stable id, not its storage filename: a
            # future storage-format change (as this one was) must not look
            # like a knowledge change to every open draft and operation.
            versions[source_id_of_name(name)] = source.source_version
            for fact in source.facts:
                if fact.fact_id in facts:
                    prior = facts[fact.fact_id].source_file
                    raise FactStoreError(
                        f"duplicate fact_id {fact.fact_id!r} in {prior} and {name}"
                    )
                facts[fact.fact_id] = fact.model_copy(update={"source_file": f"base/{name}"})
        return cls(facts, versions)

    def by_status(self, status: FactStatus | str | None = None) -> list[Fact]:
        target = FactStatus(status) if status is not None else None
        return [
            self.facts[key]
            for key in sorted(self.facts)
            if target is None or self.facts[key].status is target
        ]

    def get(self, fact_id: str, *, canonical_only: bool = False) -> Fact:
        try:
            fact = self.facts[fact_id]
        except KeyError as exc:
            raise FactStoreError(f"unknown fact_id: {fact_id}") from exc
        if canonical_only and fact.status is not FactStatus.CANONICAL:
            raise FactStoreError(f"fact is not canonical: {fact_id} ({fact.status})")
        return fact

    def rendering(self, fact_id: str, language: str) -> str:
        fact = self.get(fact_id, canonical_only=True)
        value = fact.renderings.get(language)
        if not value:
            raise FactStoreError(f"fact {fact_id} has no {language!r} rendering")
        return value

    def delete(self, fact_id: str) -> Fact:
        """One-way transition to `deleted` from any live status.

        Permitted whatever depends on the fact (state-and-use-cases.md §17). Only an
        already-deleted fact is refused.
        """
        fact = self.get(fact_id)
        if fact.status is FactStatus.DELETED:
            raise FactStoreError(f"fact is already deleted: {fact_id}")
        deleted = fact.model_copy(update={"status": FactStatus.DELETED})
        self.facts[fact_id] = deleted
        return deleted


def parse_fact_source(text: str, *, origin: str) -> FactSource:
    """Parse one fact source document. `origin` only names it in errors."""
    try:
        payload = json.loads(text)
        return FactSource.model_validate(payload)
    except (json.JSONDecodeError, ValueError) as exc:
        raise FactStoreError(f"invalid fact source {origin}: {exc}") from exc


def render_fact_source(source: FactSource) -> str:
    return json.dumps(source.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"


def _next_source_version(version: str) -> str:
    match = SEMVER.match(version)
    if not match:
        raise FactStoreError(f"fact source version is not semantic: {version!r}")
    major, minor, patch = (int(part) for part in match.groups())
    return f"{major}.{minor}.{patch + 1}"


def source_name_of(fact: Fact) -> str:
    """The canonical source file a fact belongs to, by name only."""
    name = fact.source_file.rsplit("/", 1)[-1]
    if name not in FACT_SOURCE_NAMES:
        raise FactStoreError(f"fact {fact.fact_id} has no canonical source file")
    return name


def build_new_fact(store: FactStore, source_name: str, payload: dict[str, Any]) -> Fact:
    """The record a new fact would become, before anything is stored: active at once."""
    if source_name not in FACT_SOURCE_NAMES:
        raise FactStoreError(
            f"unknown canonical fact source: {source_name} "
            f"(expected one of {', '.join(FACT_SOURCE_NAMES)})"
        )
    fact_id = payload.get("fact_id")
    if fact_id in store.facts:
        existing = store.facts[fact_id]
        raise FactStoreError(
            f"fact already exists: {fact_id} in {existing.source_file} ({existing.status})"
        )
    return Fact.model_validate(
        {
            **{
                key: value for key, value in payload.items() if key not in {"status", "source_file"}
            },
            "status": FactStatus.CANONICAL.value,
            "confirmed_at": payload.get("confirmed_at") or utc_now()[:10],
            "source_file": "",
        }
    )


def with_new_fact(source: FactSource, record: Fact) -> FactSource:
    """The source file's next content with one fact appended, at its next version."""
    return FactSource(
        source_version=_next_source_version(source.source_version),
        facts=[*source.facts, record],
    )
