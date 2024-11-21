"""Contract documents: record, sha256, void, list."""

import pytest
from tests.livery_fixtures import draft, seed

from hoofline.contract_documents import list_documents, record_document, void_document
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_record_void_list(yard_store: Store) -> None:
    horse_ref, owner_ref, _ = seed(yard_store)
    ref = str(draft(yard_store, horse_ref, owner_ref)["ref"])
    doc = record_document(
        yard_store,
        actor="jo",
        ref=ref,
        kind="signed_contract",
        title="Signed livery agreement",
        location="files/con-1.pdf",
        sha256="A" * 64,
        signed_on="2026-01-01",
    )
    assert doc["sha256"] == "a" * 64 and doc["status"] == "recorded"
    with pytest.raises(ValidationError, match="64 hex"):
        record_document(
            yard_store,
            actor="jo",
            ref=ref,
            kind="other",
            title="Bad hash",
            location="x",
            sha256="xyz",
        )
    voided = void_document(
        yard_store, actor="jo", document_id=int(str(doc["id"])), reason="superseded scan"
    )
    assert voided["status"] == "void" and voided["void_reason"] == "superseded scan"
    with pytest.raises(ConflictError, match="already void"):
        void_document(yard_store, actor="jo", document_id=int(str(doc["id"])), reason="again")
    page = list_documents(yard_store, ref=ref, page=Page(), status="void")
    assert page["total"] == 1
