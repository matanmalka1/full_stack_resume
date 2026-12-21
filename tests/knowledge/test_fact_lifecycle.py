from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from helpers import (
    actor_of,
    approve_active_draft,
    edit_document_claim,
    persisted_counts,
    seed_analysis_for_command,
    seed_draft,
    services_transactions,
    stored_document,
    validate_active_draft,
)
from helpers import working_claim as _working_claim
from sqlalchemy import delete, select, update
from sqlalchemy.exc import ProgrammingError

from cv_engine.application.commands import AnalyzeCommand, BuildFromAnalysisCommand
from cv_engine.application.errors import (
    KnowledgeRejected,
    StateConflict,
    UnknownRecord,
)
from cv_engine.domain.contracts.knowledge import FactStatus
from cv_engine.domain.document import ContentCheck, PreparationState
from cv_engine.domain.facts import FactStore
from cv_engine.infrastructure.persistence.knowledge_lifecycle import (
    SqlAlchemyKnowledgeLifecycleRepository,
)
from cv_engine.infrastructure.persistence.tables import candidate_contexts, fact_events
from cv_engine.runtime.composition import Services, build_services
from cv_engine.runtime.paths import AppPaths

NEW_FACT = {
    "fact_id": "situational.postgres",
    "meaning": "Used PostgreSQL for local application state in a personal project.",
    "renderings": {"en": "Used PostgreSQL for local application state in a personal project."},
    "tags": ["development", "situational", "databases"],
    "resume_style": "bullet",
}


def _knowledge_persistence(services: Services):
    transactions = services_transactions(services)
    return transactions, SqlAlchemyKnowledgeLifecycleRepository(transactions)


def _reload(services: Services) -> FactStore:
    """Read the fact store back from the database, as a later process would."""
    return build_services(services.paths).knowledge.facts(actor_of(services).user_id)


def _fact_store_version(database_engine) -> int:
    with database_engine.connect() as connection:
        return connection.execute(select(candidate_contexts.c.fact_store_version)).scalar_one()


def test_new_fact_is_active_at_once_and_contextual_identity_is_generated(
    services: Services,
) -> None:
    result = services.knowledge_lifecycle.add_fact(
        actor_of(services), "situational_skills.json", dict(NEW_FACT)
    )

    assert result.fact.status is FactStatus.CANONICAL
    assert result.fact.confirmed_at
    stored = _reload(services).get("situational.postgres", canonical_only=True)
    assert stored.source_file == "base/situational_skills.json"
    events = services.knowledge_queries.fact_history(
        actor_of(services), "situational.postgres"
    ).events
    assert [(event.event_type, event.from_status, event.to_status) for event in events] == [
        ("fact_created", None, "canonical"),
    ]

    payload = {key: value for key, value in NEW_FACT.items() if key != "fact_id"}
    contextual = services.knowledge_lifecycle.create_fact(
        actor_of(services), "situational_skills.json", payload
    )
    assert uuid.UUID(contextual.fact.fact_id).version == 4
    assert contextual.fact.status is FactStatus.CANONICAL
    with pytest.raises(KnowledgeRejected, match="not user-editable"):
        services.knowledge_lifecycle.create_fact(
            actor_of(services), "situational_skills.json", dict(NEW_FACT)
        )


def test_attachment_target_projection_exposes_sections_without_profile_documents(
    services: Services,
) -> None:
    targets = services.knowledge_queries.fact_attachment_targets(
        actor_of(services),
    )
    development = next(item for item in targets.profiles if item.profile == "development")
    assert development.label
    assert development.sections
    assert all(not section.attached and not section.pinned for section in development.sections)

    knowledge = services.knowledge_queries.load_knowledge(
        actor_of(services),
    )
    source_profile = knowledge.profiles.get("development")
    source_section = next(section for section in source_profile.sections if section.fact_ids)
    existing_id = source_section.fact_ids[0]
    existing = services.knowledge_queries.fact_attachment_targets(actor_of(services), existing_id)
    projected_profile = next(item for item in existing.profiles if item.profile == "development")
    projected_section = next(
        item for item in projected_profile.sections if item.section == source_section.name_en
    )
    assert projected_section.attached
    assert projected_section.pinned is (existing_id in source_section.pinned_fact_ids)

    with pytest.raises(UnknownRecord, match="unknown fact_id"):
        services.knowledge_queries.fact_attachment_targets(actor_of(services), "does-not-exist")


def test_create_fact_from_claim_preserves_exact_claim_text(drafted_application) -> None:
    setup = drafted_application("Claim Knowledge Co")
    services, application_id = setup
    claim = _working_claim(services, application_id, "sales.cycle.account_management")
    exact_text = "Introduced a weekly pipeline review with the Sales team."
    edit_document_claim(
        services,
        application_id,
        claim.claim_id,
        ["sales.cycle.account_management"],
        text=exact_text,
    )

    created = services.knowledge_lifecycle.create_fact_from_claim(
        actor_of(services),
        application_id,
        claim.claim_id,
        source="sales.json",
        meaning="Introduced a weekly pipeline review with the Sales team.",
        tags=["sales", "leadership", "pipeline"],
    )

    assert uuid.UUID(created.fact.fact_id).version == 4
    assert created.fact.renderings["en"] == exact_text
    assert created.fact.status is FactStatus.CANONICAL


def _refuse_events(services: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse_event(self, _tx, **_values):
        raise ValueError("simulated audit insertion failure")

    _transactions, store = _knowledge_persistence(services)
    monkeypatch.setattr(type(store), "record_fact_event", refuse_event)


def test_audit_failure_writes_no_part_of_the_mutation(
    services: Services, monkeypatch: pytest.MonkeyPatch, database_engine
) -> None:
    """The fact, its event and the fact-store version are one transaction (§18.2)."""
    before = persisted_counts(database_engine)
    version = _fact_store_version(database_engine)
    _refuse_events(services, monkeypatch)

    with pytest.raises(ValueError, match="audit insertion failure"):
        services.knowledge_lifecycle.add_fact(
            actor_of(services), "situational_skills.json", dict(NEW_FACT)
        )

    assert persisted_counts(database_engine) == before
    assert _fact_store_version(database_engine) == version
    assert "situational.postgres" not in _reload(services).facts


def _use(setup, fact_id: str):
    return setup.services.knowledge_lifecycle.use_fact(
        actor_of(setup.services),
        fact_id,
        application_id=setup.application_id,
        job_analysis_id=setup.analysis_id,
        profile="account-manager",
        section="Work Experience",
    )


def test_use_fact_attaches_it_to_the_documents_profile_and_writes_no_document(
    drafted_application,
) -> None:
    setup = drafted_application("Contextual Knowledge Co")
    services, application_id = setup
    created = services.knowledge_lifecycle.add_fact(
        actor_of(services),
        "sales.json",
        {**NEW_FACT, "fact_id": "sales.contextual.used", "tags": ["sales", "pipeline"]},
        application_id=application_id,
    )

    before = stored_document(services, application_id)
    result = _use(setup, created.fact.fact_id)

    assert result.pinned
    assert stored_document(services, application_id) == before
    profile = services.knowledge.load(actor_of(services).user_id).profiles.get("account-manager")
    work = next(spec for spec in profile.sections if spec.name_en == "Work Experience")
    assert created.fact.fact_id in work.pinned_fact_ids
    events = services.knowledge_queries.fact_history(
        actor_of(services), created.fact.fact_id
    ).events
    assert [event.event_type for event in events] == ["fact_created", "fact_attached_to_profile"]


def test_a_mutation_from_a_stale_read_is_refused_not_merged(
    services: Services, monkeypatch: pytest.MonkeyPatch, database_engine
) -> None:
    """The fact-store version is the optimistic check between two mutations (§18.2).

    A second command that read Knowledge before the first one committed would write
    over it; it is refused instead, and writes nothing.
    """
    transactions = services_transactions(services)
    with transactions.read() as tx:
        stale = services.knowledge.state(tx, actor_of(services).user_id)
    services.knowledge_lifecycle.add_fact(
        actor_of(services), "situational_skills.json", dict(NEW_FACT)
    )
    before = persisted_counts(database_engine)
    monkeypatch.setattr(services.knowledge, "state", lambda _tx, _user_id: stale)

    with pytest.raises(StateConflict, match="changed while it was being written"):
        services.knowledge_lifecycle.add_fact(
            actor_of(services),
            "situational_skills.json",
            {**NEW_FACT, "fact_id": "situational.concurrent"},
        )

    assert persisted_counts(database_engine) == before


def test_use_fact_audit_failure_leaves_the_binding_as_it_was(
    drafted_application, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup = drafted_application("Contextual Rollback Co")
    services, application_id = setup
    created = services.knowledge_lifecycle.add_fact(
        actor_of(services),
        "sales.json",
        {**NEW_FACT, "fact_id": "sales.contextual.rollback", "tags": ["sales", "pipeline"]},
        application_id=application_id,
    )
    profile_before = services.knowledge.load(actor_of(services).user_id).profiles.get(
        "account-manager"
    )
    _refuse_events(services, monkeypatch)

    with pytest.raises(ValueError, match="audit insertion failure"):
        _use(setup, created.fact.fact_id)

    assert (
        services.knowledge.load(actor_of(services).user_id).profiles.get("account-manager")
        == profile_before
    )


def _change(services: Services, change: str, fact_id: str):
    if change == "edit":
        return services.knowledge_lifecycle.edit_fact(
            actor_of(services), fact_id, {"renderings": {"en": "Reworded by the user."}}
        )
    return services.knowledge_lifecycle.delete_fact(
        actor_of(services), fact_id, explicitly_confirmed=True
    )


@pytest.mark.parametrize("change", ["edit", "delete"])
def test_changing_a_fact_a_ready_document_uses_only_outdates_the_document(
    ready_application, change: str
) -> None:
    """U14: any fact, at any time. The document is not written and nothing blocks it."""
    setup = ready_application("Changed Fact Co")
    services, application_id = setup
    fact_id = "sales.cycle.account_management"
    before = stored_document(services, application_id)
    recorded = len(services.knowledge_queries.fact_history(actor_of(services), fact_id).events)

    _change(services, change, fact_id)

    assert stored_document(services, application_id) == before
    detail = services.queries.application_detail(actor_of(services), application_id)
    assert detail.preparation_state is PreparationState.DRAFT_IN_PROGRESS
    assert detail.content_check is ContentCheck.OUTDATED
    assert detail.blocked_actions == []
    assert {"check", "approve", "edit"} <= set(detail.available_actions)
    events = services.knowledge_queries.fact_history(actor_of(services), fact_id).events
    assert len(events) == recorded + 1
    assert events[-1].event_type == ("fact_edited" if change == "edit" else "fact_deleted")


@pytest.mark.parametrize("change", ["edit", "delete"])
def test_a_changed_fact_leaves_its_presentation_rule(services: Services, change: str) -> None:
    """A rule holds wording written for the facts as they were, so it stops applying."""
    fact_id = "sales.metric.performance"

    def rules() -> list[str]:
        store = services.knowledge.load(actor_of(services).user_id).presentations
        return [rule.rule_id for rule in store.rules if fact_id in rule.fact_ids]

    assert rules()
    _change(services, change, fact_id)
    assert rules() == []


def test_every_fact_but_the_name_can_be_deleted(services: Services) -> None:
    """Contacts and dated roles included: what refers to them lets them go."""
    owner = actor_of(services)
    knowledge = services.knowledge.load(owner.user_id)
    name = knowledge.candidate.name_fact_id
    for fact in knowledge.facts.by_status(FactStatus.CANONICAL):
        if fact.fact_id != name:
            services.knowledge_lifecycle.delete_fact(owner, fact.fact_id, explicitly_confirmed=True)

    left = services.knowledge.load(owner.user_id)
    assert [fact.fact_id for fact in left.facts.by_status(FactStatus.CANONICAL)] == [name]
    assert left.candidate.contact_fact_ids == []
    with pytest.raises(KnowledgeRejected, match="edited but not deleted"):
        services.knowledge_lifecycle.delete_fact(owner, name, explicitly_confirmed=True)
    services.knowledge_lifecycle.edit_fact(owner, name, {"renderings": {"en": "New Name"}})
    assert services.knowledge.load(owner.user_id).candidate.names == {"en": "New Name"}
    assert services.maintenance.reconcile().passed


def test_an_edit_that_changes_nothing_or_too_much_is_refused(services: Services) -> None:
    owner = actor_of(services)
    services.knowledge_lifecycle.add_fact(owner, "situational_skills.json", dict(NEW_FACT))
    fact_id = NEW_FACT["fact_id"]
    for changes, message in (
        ({}, "at least one field"),
        ({"meaning": NEW_FACT["meaning"]}, "changes nothing"),
        ({"status": "deleted"}, "not editable"),
        ({"renderings": {"he": "עברית בלבד"}}, "English rendering"),
    ):
        with pytest.raises(KnowledgeRejected, match=message):
            services.knowledge_lifecycle.edit_fact(owner, fact_id, changes)
    services.knowledge_lifecycle.delete_fact(owner, fact_id, explicitly_confirmed=True)
    with pytest.raises(KnowledgeRejected, match="deleted fact cannot be edited"):
        services.knowledge_lifecycle.edit_fact(owner, fact_id, {"meaning": "later"})


def test_an_unrelated_fact_change_leaves_a_document_approvable(drafted_application) -> None:
    """Only the facts a document depends on are its concern (state-and-use-cases §6).

    A fact created for nothing this document cites moves the canonical surface
    (`facts.version`) but not the document's basis, and the document still passes its
    check and approves: there is no store-wide version check to fail.
    """
    setup = drafted_application("Unrelated Fact Co")
    services, application_id = setup
    before = _reload(services)
    services.knowledge_lifecycle.add_fact(
        actor_of(services), "situational_skills.json", dict(NEW_FACT)
    )
    assert _reload(services).version != before.version

    approved = approve_active_draft(services, application_id)
    assert approved.passed, approved.report


def test_lifecycle_refuses_duplicate_unconfirmed_and_repeated_deletion(
    services: Services,
) -> None:
    """A fact ID is unique across every source; and deletion is confirmed, one-way, excluded from
    the default listing and targets, and keeps the lifecycle trail."""
    services.knowledge_lifecycle.add_fact(
        actor_of(services), "situational_skills.json", dict(NEW_FACT)
    )

    with pytest.raises(KnowledgeRejected, match="fact already exists"):
        services.knowledge_lifecycle.add_fact(
            actor_of(services), "situational_skills.json", dict(NEW_FACT)
        )
    with pytest.raises(KnowledgeRejected, match="fact already exists"):
        services.knowledge_lifecycle.add_fact(
            actor_of(services), "common.json", {**NEW_FACT, "meaning": "different meaning"}
        )

    fact_id = "situational.postgres"

    with pytest.raises(KnowledgeRejected, match="explicit confirmation"):
        services.knowledge_lifecycle.delete_fact(
            actor_of(services), fact_id, explicitly_confirmed=False
        )

    deleted = services.knowledge_lifecycle.delete_fact(
        actor_of(services), fact_id, explicitly_confirmed=True
    )
    assert deleted.fact.status is FactStatus.DELETED
    stored = _reload(services).get(fact_id)
    assert stored.status is FactStatus.DELETED

    # One-way: deleting an already-deleted fact is refused.
    with pytest.raises(KnowledgeRejected, match="already deleted"):
        services.knowledge_lifecycle.delete_fact(
            actor_of(services), fact_id, explicitly_confirmed=True
        )

    # Excluded from the default listing; still reachable by explicit filter and by ID.
    default_listing = services.knowledge_queries.list_facts(
        actor_of(services),
    )
    assert fact_id not in {item.fact.fact_id for item in default_listing.items}
    deleted_listing = services.knowledge_queries.list_facts(actor_of(services), "deleted")
    assert fact_id in {item.fact.fact_id for item in deleted_listing.items}
    assert (
        services.knowledge_queries.show_fact(actor_of(services), fact_id).fact.status
        is FactStatus.DELETED
    )

    # Excluded from attachment targets, and refused by attach.
    with pytest.raises(UnknownRecord, match="deleted"):
        services.knowledge_queries.fact_attachment_targets(actor_of(services), fact_id)
    with pytest.raises(KnowledgeRejected, match="deleted fact cannot enter"):
        services.knowledge_lifecycle.attach_fact(
            actor_of(services), fact_id, "account-manager", "Work Experience"
        )

    # The lifecycle trail is preserved, not erased.
    history = services.knowledge_queries.fact_history(actor_of(services), fact_id)
    assert [event.to_status for event in history.events] == ["canonical", "deleted"]


def test_lifecycle_survives_process_boundaries_over_http(
    live_api_server, project_root: Path, database_url: str
) -> None:
    """The HTTP fact journey, each step a separate request against a separately started server.

    The in-process API tests share one composition root, so they cannot show
    that a promotion is durable rather than held in a live object graph. Here
    every call crosses a real socket into a process this test did not build,
    and the final assertion reads the fact back from the database in this one.
    """
    created = live_api_server.post(
        "/facts",
        {
            "source": "situational_skills.json",
            "meaning": NEW_FACT["meaning"],
            "renderings": NEW_FACT["renderings"],
            "tags": ["development", "situational"],
            "resume_style": "bullet",
        },
    )
    assert created.status == 201, created.body
    fact_id = created.json["fact"]["fact_id"]
    # Usable at once.
    assert created.json["fact"]["status"] == "canonical"
    assert created.json["fact"]["meaning"] == NEW_FACT["meaning"]
    assert created.json["event_id"]
    # Identity is generated, never supplied: the caller could not have chosen it.
    assert fact_id and fact_id != "situational.postgres"

    detail = live_api_server.get(f"/facts/{fact_id}")
    assert detail.status == 200, detail.body
    assert detail.json["fact"]["fact_id"] == fact_id
    assert detail.json["events"], "a created fact has at least its creation event"

    listed = live_api_server.get("/facts", params={"status": "canonical"})
    assert listed.status == 200, listed.body
    assert fact_id in {item["fact"]["fact_id"] for item in listed.json["items"]}

    history = live_api_server.get(f"/facts/{fact_id}/history")
    assert history.status == 200, history.body
    transitions = [(event["from_status"], event["to_status"]) for event in history.json["events"]]
    assert transitions == [(None, "canonical")]

    # The database is the record, not the server's memory.
    reader = build_services(AppPaths.from_root(project_root), database_url=database_url)
    stored = reader.knowledge.facts(actor_of(reader).user_id).get(fact_id)
    assert stored.status is FactStatus.CANONICAL


def test_lifecycle_events_are_immutable_and_carry_their_owner(services: Services) -> None:
    result = services.knowledge_lifecycle.add_fact(
        actor_of(services), "situational_skills.json", dict(NEW_FACT)
    )
    transactions, store = _knowledge_persistence(services)
    owner = actor_of(services).user_id
    with transactions.read() as tx:
        recorded = (
            transactions.connection_for(tx)
            .execute(select(fact_events.c.user_id).where(fact_events.c.id == result.event_id))
            .scalar_one()
        )
    assert recorded == owner

    with pytest.raises(ProgrammingError, match="immutable record"):
        with transactions.write() as tx:
            connection = transactions.connection_for(tx, access="write")
            connection.execute(update(fact_events).values(to_status="canonical"))
    with pytest.raises(ProgrammingError, match="immutable record"):
        with transactions.write() as tx:
            connection = transactions.connection_for(tx, access="write")
            connection.execute(delete(fact_events))


def test_captured_claim_becomes_a_usable_fact_end_to_end(drafted_application) -> None:
    """The full product path a new fact has to travel.

    An unsupported manual edit becomes a `pending` claim that blocks approval;
    the claim's own wording is captured as a fact, offered to the Profile section,
    and only then may a claim link to it and validate.
    """
    setup = drafted_application("Lifecycle Co")
    services, app_id = setup
    claim = _working_claim(services, app_id, "sales.cycle.account_management")
    text = "Introduced a weekly pipeline review with the Sales team."

    edited = edit_document_claim(
        services, app_id, claim.claim_id, ["sales.cycle.account_management"], text=text
    )
    assert claim.claim_id in edited.pending_claim_ids
    assert not validate_active_draft(services, app_id).passed

    captured = services.knowledge_lifecycle.create_fact_from_claim(
        actor_of(services),
        app_id,
        claim.claim_id,
        source="sales.json",
        meaning="Introduced a weekly pipeline review with the Sales team.",
        tags=["sales", "leadership", "pipeline"],
    )
    assert captured.fact.status is FactStatus.CANONICAL
    assert captured.fact.renderings["en"] == text
    assert captured.fact.resume_style == claim.style
    fact_id = captured.fact.fact_id

    edit_document_claim(services, app_id, claim.claim_id, [fact_id], text=text)
    checked = validate_active_draft(services, app_id)
    assert not checked.passed
    assert any(issue.code == "fact-outside-profile-section" for issue in checked.report.issues)

    services.knowledge_lifecycle.attach_fact(
        actor_of(services),
        fact_id,
        "account-manager",
        "Work Experience",
        pin=True,
    )
    refreshed = seed_analysis_for_command(
        services,
        AnalyzeCommand(
            application_id=app_id,
            job_text_hash=setup.job_text_hash,
        ),
    )
    services.draft_editing.build_from_analysis(
        actor_of(services),
        BuildFromAnalysisCommand(
            application_id=app_id,
            analysis_id=refreshed.analysis_id,
            expected_document_hash=stored_document(services, app_id).document_hash,
        ),
    )
    seed_draft(services, app_id)
    assert validate_active_draft(services, app_id).passed
    selected = _working_claim(services, app_id, fact_id)
    assert selected.claim_type == "canonical"
    assert selected.text == text
    events = services.knowledge_queries.fact_history(actor_of(services), fact_id).events
    assert [event.event_type for event in events] == [
        "fact_created",
        "fact_attached_to_profile",
    ]
    assert events[0].application_id == app_id
    assert events[0].claim_id == claim.claim_id
