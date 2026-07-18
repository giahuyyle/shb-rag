from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.app.config import AppSettings
from backend.app.main import create_app
from backend.app.models import DocumentCategory, DocumentCreate, RegulatoryStatus
from backend.app.services import SQLiteDocumentStore


ADMIN_AUTH = ("admin", "local-secret")


def make_client(
    tmp_path: Path,
    *,
    configured: bool = True,
) -> tuple[TestClient, SQLiteDocumentStore, Path]:
    data_dir = tmp_path / "data"
    store = SQLiteDocumentStore(data_dir)
    settings = AppSettings(
        data_dir=data_dir,
        admin_username=ADMIN_AUTH[0] if configured else None,
        admin_password=ADMIN_AUTH[1] if configured else None,
        chat_url="http://chat.test",
    )
    return TestClient(create_app(settings=settings, document_store=store)), store, data_dir


def upload_document(
    client: TestClient,
    *,
    filename: str = "new_policy.pdf",
    content: bytes = b"fictional pdf bytes",
    data: dict[str, str] | None = None,
) -> dict:
    response = client.post(
        "/api/v1/documents",
        auth=ADMIN_AUTH,
        files={"file": (filename, BytesIO(content), "application/pdf")},
        data=data or {},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_health_reports_mock_mode(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "shb-rag-api",
        "version": "0.2.0",
        "mock": True,
    }


def test_seeded_documents_are_public_fictional_and_read_only(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        response = client.get("/api/v1/documents")
        mutation = client.patch(
            "/api/v1/documents/demo-retail-lending-2-1",
            auth=ADMIN_AUTH,
            json={"title": "Changed"},
        )

    payload = response.json()
    assert response.status_code == 200
    assert payload["total"] == 4
    assert all(document["fictional"] for document in payload["documents"])
    assert all(not document["has_file"] for document in payload["documents"])
    assert mutation.status_code == 403
    assert mutation.json()["error"]["code"] == "read_only_document"


def test_document_writes_require_valid_basic_auth(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path)
    files = {"file": ("policy.pdf", b"contents", "application/pdf")}
    with client:
        missing = client.post("/api/v1/documents", files=files)
        invalid = client.post(
            "/api/v1/documents",
            auth=("admin", "wrong"),
            files={"file": ("policy.pdf", b"contents", "application/pdf")},
        )

    for response in (missing, invalid):
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == 'Basic realm="SHB Document Admin"'
        assert response.json()["error"]["code"] == "admin_auth_required"


def test_missing_admin_configuration_leaves_public_routes_running(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path, configured=False)
    with client:
        health = client.get("/health")
        documents = client.get("/api/v1/documents")
        write = client.post(
            "/api/v1/documents",
            files={"file": ("policy.pdf", b"contents", "application/pdf")},
        )
        admin = client.get("/admin")

    assert health.status_code == 200
    assert documents.status_code == 200
    assert write.status_code == 503
    assert write.json()["error"]["code"] == "admin_not_configured"
    assert admin.status_code == 503
    assert "Set ADMIN_USERNAME and ADMIN_PASSWORD" in admin.text


def test_upload_persists_file_metadata_and_checksum_across_store_restarts(
    tmp_path: Path,
) -> None:
    client, _, data_dir = make_client(tmp_path)
    content = b"persistent policy content"
    with client:
        uploaded = upload_document(
            client,
            content=content,
            data={
                "title": "Retail Credit Policy",
                "category": "policy",
                "issuer": "Demo Credit Office",
                "version": "3.2",
                "effective_date": "2026-07-01",
                "regulatory_status": "effective",
                "tags": "Credit, Retail, credit",
                "notes": "Local compliance copy",
            },
        )

    assert uploaded["filename"] == "new_policy.pdf"
    assert uploaded["fictional"] is False
    assert uploaded["has_file"] is True
    assert uploaded["status"] == "not_indexed"
    assert uploaded["category"] == "policy"
    assert uploaded["regulatory_status"] == "effective"
    assert uploaded["tags"] == ["Credit", "Retail"]
    assert len(uploaded["sha256"]) == 64
    stored_files = list((data_dir / "uploads").iterdir())
    assert len(stored_files) == 1
    assert stored_files[0].read_bytes() == content
    assert stored_files[0].name != uploaded["filename"]

    restarted_store = SQLiteDocumentStore(data_dir)
    persisted = restarted_store.get_document(uploaded["id"])
    assert persisted.title == "Retail Credit Policy"
    assert persisted.version == "3.2"
    assert persisted.tags == ["Credit", "Retail"]


def test_original_file_download_is_exact_and_protected(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path)
    original = b"exact bytes\x00\x01"
    with client:
        uploaded = upload_document(client, content=original)
        unauthenticated = client.get(f"/api/v1/documents/{uploaded['id']}/content")
        downloaded = client.get(
            f"/api/v1/documents/{uploaded['id']}/content", auth=ADMIN_AUTH
        )

    assert unauthenticated.status_code == 401
    assert downloaded.status_code == 200
    assert downloaded.content == original
    assert 'filename="new_policy.pdf"' in downloaded.headers["content-disposition"]


def test_metadata_patch_normalizes_fields_and_supports_filtering(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        uploaded = upload_document(client)
        response = client.patch(
            f"/api/v1/documents/{uploaded['id']}",
            auth=ADMIN_AUTH,
            json={
                "title": "Updated Policy",
                "category": "regulation",
                "issuer": "  SBV Demo  ",
                "version": " 4.0 ",
                "regulatory_status": "superseded",
                "tags": ["Basel", "basel", "Risk"],
                "notes": "  Historical copy  ",
            },
        )
        filtered = client.get(
            "/api/v1/documents",
            params={"search": "SBV", "regulatory_status": "superseded"},
        )

    assert response.status_code == 200
    updated = response.json()
    assert updated["title"] == "Updated Policy"
    assert updated["issuer"] == "SBV Demo"
    assert updated["version"] == "4.0"
    assert updated["tags"] == ["Basel", "Risk"]
    assert filtered.json()["total"] == 1
    assert filtered.json()["documents"][0]["id"] == uploaded["id"]


def test_metadata_patch_rejects_null_required_fields(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        uploaded = upload_document(client)
        response = client.patch(
            f"/api/v1/documents/{uploaded['id']}",
            auth=ADMIN_AUTH,
            json={"title": None, "category": None},
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_delete_removes_database_record_and_local_file(tmp_path: Path) -> None:
    client, _, data_dir = make_client(tmp_path)
    with client:
        uploaded = upload_document(client)
        response = client.delete(
            f"/api/v1/documents/{uploaded['id']}", auth=ADMIN_AUTH
        )
        missing = client.get(f"/api/v1/documents/{uploaded['id']}")

    assert response.status_code == 204
    assert missing.status_code == 404
    assert list((data_dir / "uploads").iterdir()) == []


def test_filename_is_sanitized_and_storage_stays_inside_upload_directory(
    tmp_path: Path,
) -> None:
    client, _, data_dir = make_client(tmp_path)
    with client:
        uploaded = upload_document(client, filename="../../secret.pdf")

    assert uploaded["filename"] == "secret.pdf"
    assert not (tmp_path / "secret.pdf").exists()
    assert len(list((data_dir / "uploads").iterdir())) == 1


def test_failed_database_insert_cleans_up_staged_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, store, _ = make_client(tmp_path)
    handle, staged_path = store.create_staging_file()
    handle.write(b"content")
    handle.close()

    def broken_connect():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(store, "_connect", broken_connect)
    with pytest.raises(RuntimeError, match="database unavailable"):
        store.create_document(
            staged_file=staged_path,
            filename="policy.pdf",
            media_type="application/pdf",
            size_bytes=7,
            sha256="a" * 64,
            metadata=DocumentCreate(),
        )

    assert list(store.upload_dir.iterdir()) == []


def test_unsupported_empty_and_oversized_uploads_are_rejected(tmp_path: Path) -> None:
    client, _, data_dir = make_client(tmp_path)
    with client:
        unsupported = client.post(
            "/api/v1/documents",
            auth=ADMIN_AUTH,
            files={"file": ("sheet.xlsx", b"data", "application/octet-stream")},
        )
        empty = client.post(
            "/api/v1/documents",
            auth=ADMIN_AUTH,
            files={"file": ("empty.txt", b"", "text/plain")},
        )
        oversized = client.post(
            "/api/v1/documents",
            auth=ADMIN_AUTH,
            files={"file": ("large.txt", b"x" * (20 * 1024 * 1024 + 1), "text/plain")},
        )

    assert unsupported.status_code == 415
    assert unsupported.json()["error"]["code"] == "unsupported_file_type"
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "empty_file"
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "file_too_large"
    assert list((data_dir / "uploads").iterdir()) == []
    assert list((data_dir / "tmp").iterdir()) == []


def test_admin_html_supports_upload_edit_and_delete_confirmation(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        unauthorized = client.get("/admin")
        dashboard = client.get("/admin", auth=ADMIN_AUTH)
        created = client.post(
            "/admin/documents",
            auth=ADMIN_AUTH,
            files={"file": ("circular.pdf", b"content", "application/pdf")},
            data={"title": "Local Circular", "category": "circular", "tags": "risk, local"},
            follow_redirects=False,
        )
        catalog = client.get(created.headers["location"], auth=ADMIN_AUTH)
        document = next(
            item
            for item in client.get("/api/v1/documents").json()["documents"]
            if item["title"] == "Local Circular"
        )
        edit_page = client.get(
            f"/admin/documents/{document['id']}/edit", auth=ADMIN_AUTH
        )
        updated = client.post(
            f"/admin/documents/{document['id']}/edit",
            auth=ADMIN_AUTH,
            data={
                "title": "Updated Circular",
                "category": "circular",
                "regulatory_status": "effective",
                "issuer": "Demo Issuer",
                "version": "1.0",
                "effective_date": "2026-07-18",
                "tags": "risk, local",
                "notes": "Managed locally",
            },
            follow_redirects=False,
        )
        delete_page = client.get(
            f"/admin/documents/{document['id']}/delete", auth=ADMIN_AUTH
        )
        deleted = client.post(
            f"/admin/documents/{document['id']}/delete",
            auth=ADMIN_AUTH,
            follow_redirects=False,
        )

    assert unauthorized.status_code == 401
    assert dashboard.status_code == 200
    assert "Knowledge documents" in dashboard.text
    assert "Synthetic demo fixtures" in dashboard.text
    assert created.status_code == 303
    assert "Local Circular" in catalog.text
    assert edit_page.status_code == 200
    assert "SHA-256" in edit_page.text
    assert updated.status_code == 303
    assert delete_page.status_code == 200
    assert "cannot be undone" in delete_page.text
    assert deleted.status_code == 303


def test_chat_contracts_remain_deterministic_and_unicode_ready(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path)
    with client:
        first = client.post(
            "/api/v1/chat",
            json={"question": "Which version of the retail lending policy is effective?"},
        )
        second = client.post(
            "/api/v1/chat",
            json={
                "question": "Quy định mới nhất đã thay thế điều khoản nào?",
                "conversation_id": first.json()["conversation_id"],
            },
        )

    assert first.status_code == 200
    UUID(first.json()["conversation_id"])
    assert first.json()["warnings"][0]["code"] == "partial_supersession"
    assert second.status_code == 200
    assert second.json()["conversation_id"] == first.json()["conversation_id"]
    assert second.json()["citations"][0]["clause"] == "7.3"
