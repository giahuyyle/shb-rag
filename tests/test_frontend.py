import json

import httpx
import pytest

from frontend.api_client import ApiClientError, RagApiClient
from frontend.rendering import (
    admin_url,
    citation_heading,
    citation_metadata,
    document_summary,
)


def test_client_sends_unicode_and_conversation_id() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/chat"
        payload = json.loads(request.content)
        assert payload == {
            "question": "Quy định mới nhất là gì?",
            "conversation_id": "8cb72f6e-9be5-4a05-9f17-bb1bed1933bd",
        }
        return httpx.Response(
            200,
            json={
                "answer": "Demo",
                "citations": [],
                "warnings": [],
                "conversation_id": payload["conversation_id"],
                "mock": True,
            },
        )

    client = RagApiClient("http://test", transport=httpx.MockTransport(handler))
    response = client.chat(
        "Quy định mới nhất là gì?",
        "8cb72f6e-9be5-4a05-9f17-bb1bed1933bd",
    )
    client.close()

    assert response["answer"] == "Demo"


def test_client_surfaces_structured_api_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            422,
            json={"error": {"code": "validation_error", "message": "Bad question."}},
        )

    client = RagApiClient("http://test", transport=httpx.MockTransport(handler))
    with pytest.raises(ApiClientError) as exc_info:
        client.chat("question")
    client.close()

    assert exc_info.value.code == "validation_error"
    assert exc_info.value.message == "Bad question."
    assert exc_info.value.retryable is False


def test_client_reports_backend_unavailable() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    client = RagApiClient("http://test", transport=httpx.MockTransport(handler))
    with pytest.raises(ApiClientError) as exc_info:
        client.health()
    client.close()

    assert exc_info.value.code == "api_unavailable"
    assert exc_info.value.retryable is True


def test_client_reports_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    client = RagApiClient("http://test", transport=httpx.MockTransport(handler))
    with pytest.raises(ApiClientError) as exc_info:
        client.health()
    client.close()

    assert exc_info.value.code == "timeout"


def test_citation_rendering_helpers() -> None:
    citation = {
        "document_id": "demo-1",
        "title": "Demo Policy",
        "version": "2.1",
        "effective_date": "2026-01-15",
        "clause": "7.3",
        "page": 18,
    }

    assert citation_heading(citation, 1) == "[1] Demo Policy · v2.1 · Clause 7.3"
    assert citation_metadata(citation) == (
        "Effective 2026-01-15 · Page 18 · Document ID: demo-1"
    )


def test_document_summary_counts_mock_and_pending_documents() -> None:
    payload = {
        "documents": [
            {"status": "available_mock"},
            {"status": "available_mock"},
            {"status": "not_indexed"},
        ]
    }

    assert document_summary(payload) == (2, 1)


def test_admin_url_uses_public_origin_and_normalizes_trailing_slash() -> None:
    assert admin_url("http://localhost:8000/") == "http://localhost:8000/admin"
