from io import BytesIO
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient

from backend.app.main import create_app


def make_client() -> TestClient:
    return TestClient(create_app())


def test_health_reports_mock_mode() -> None:
    with make_client() as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "shb-rag-api",
        "version": "0.1.0",
        "mock": True,
    }


def test_seeded_documents_are_explicitly_fictional() -> None:
    with make_client() as client:
        response = client.get("/api/v1/documents")

    payload = response.json()
    assert response.status_code == 200
    assert payload["total"] == 4
    assert all(document["fictional"] for document in payload["documents"])
    assert all(document["source"] == "seeded_fixture" for document in payload["documents"])


def test_version_question_has_deterministic_citations_and_warning() -> None:
    with make_client() as client:
        first = client.post(
            "/api/v1/chat",
            json={"question": "Which version of the retail lending policy is currently effective?"},
        )
        second = client.post(
            "/api/v1/chat",
            json={
                "question": "Which version of the retail lending policy is currently effective?",
                "conversation_id": first.json()["conversation_id"],
            },
        )

    assert first.status_code == 200
    first_payload = first.json()
    second_payload = second.json()
    UUID(first_payload["conversation_id"])
    assert first_payload["answer"] == second_payload["answer"]
    assert first_payload["conversation_id"] == second_payload["conversation_id"]
    assert first_payload["citations"][0]["clause"] == "7.3"
    assert first_payload["citations"][0]["page"] == 18
    assert first_payload["warnings"][0]["code"] == "partial_supersession"
    assert first_payload["mock"] is True


def test_conflict_question_returns_regulatory_warning() -> None:
    with make_client() as client:
        response = client.post(
            "/api/v1/chat",
            json={"question": "Are there conflicts in the customer data rules?"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["citations"]) == 2
    assert payload["warnings"] == [
        {
            "code": "potential_conflict",
            "title": "Potential policy conflict",
            "message": (
                "The mock comparison found overlapping requirements with different levels "
                "of specificity. Human review is required."
            ),
            "severity": "warning",
        }
    ]


def test_vietnamese_unicode_question_is_accepted() -> None:
    with make_client() as client:
        response = client.post(
            "/api/v1/chat",
            json={"question": "Quy định mới nhất đã thay thế điều khoản nào?"},
        )

    assert response.status_code == 200
    assert response.json()["warnings"][0]["code"] == "partial_supersession"


def test_unknown_question_uses_mock_fallback() -> None:
    with make_client() as client:
        response = client.post("/api/v1/chat", json={"question": "What is the branch process?"})

    assert response.status_code == 200
    assert response.json()["warnings"][0]["code"] == "mock_fallback"


def test_blank_question_has_consistent_error_shape() -> None:
    with make_client() as client:
        response = client.post("/api/v1/chat", json={"question": "   "})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["details"][0]["field"] == "body.question"


def test_metadata_upload_is_listed_but_never_written_to_disk(tmp_path: Path) -> None:
    before = set(tmp_path.iterdir())
    with make_client() as client:
        response = client.post(
            "/api/v1/documents",
            files={"file": ("new_policy.pdf", BytesIO(b"fictional pdf bytes"), "application/pdf")},
        )
        listed = client.get("/api/v1/documents")

    assert response.status_code == 201
    uploaded = response.json()
    assert uploaded["filename"] == "new_policy.pdf"
    assert uploaded["status"] == "not_indexed"
    assert uploaded["source"] == "user_upload"
    assert listed.json()["total"] == 5
    assert set(tmp_path.iterdir()) == before
    assert not Path("new_policy.pdf").exists()


def test_unsupported_upload_is_rejected() -> None:
    with make_client() as client:
        response = client.post(
            "/api/v1/documents",
            files={"file": ("spreadsheet.xlsx", b"data", "application/octet-stream")},
        )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_file_type"


def test_oversized_upload_is_rejected() -> None:
    with make_client() as client:
        response = client.post(
            "/api/v1/documents",
            files={"file": ("large.txt", b"x" * (20 * 1024 * 1024 + 1), "text/plain")},
        )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"

