import hashlib
import json
import os
import sqlite3
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path, PurePath
from threading import Lock
from typing import BinaryIO
from uuid import uuid4

from backend.app.fixtures import CITATIONS, SEEDED_DOCUMENTS
from backend.app.models import (
    ChatRequest,
    ChatResponse,
    DocumentCategory,
    DocumentCreate,
    DocumentMetadata,
    DocumentUpdate,
    RegulatoryStatus,
    RegulatoryWarning,
)


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024
ALLOWED_UPLOADS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
}


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers or {}
        super().__init__(message)


class SQLiteDocumentStore:
    """Persistent metadata catalog backed by SQLite and a managed local file directory."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir.resolve()
        self.upload_dir = self.data_dir / "uploads"
        self.temp_dir = self.data_dir / "tmp"
        self.db_path = self.data_dir / "documents.db"
        self._write_lock = Lock()
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self._initialize_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize_schema(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    stored_filename TEXT NOT NULL UNIQUE,
                    media_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL CHECK(size_bytes > 0),
                    sha256 TEXT NOT NULL,
                    uploaded_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    category TEXT NOT NULL,
                    issuer TEXT,
                    version TEXT,
                    effective_date TEXT,
                    regulatory_status TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    notes TEXT
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_documents_updated_at ON documents(updated_at DESC)"
            )

    def list_documents(
        self,
        *,
        search: str | None = None,
        category: DocumentCategory | None = None,
        regulatory_status: RegulatoryStatus | None = None,
    ) -> list[DocumentMetadata]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM documents ORDER BY updated_at DESC"
            ).fetchall()
        documents = [*SEEDED_DOCUMENTS, *(self._row_to_document(row) for row in rows)]
        normalized_search = (search or "").strip().casefold()
        if normalized_search:
            documents = [
                document
                for document in documents
                if normalized_search
                in " ".join(
                    [
                        document.title,
                        document.filename,
                        document.issuer or "",
                        document.version or "",
                        *document.tags,
                    ]
                ).casefold()
            ]
        if category is not None:
            documents = [document for document in documents if document.category == category]
        if regulatory_status is not None:
            documents = [
                document
                for document in documents
                if document.regulatory_status == regulatory_status
            ]
        return documents

    def get_document(self, document_id: str) -> DocumentMetadata:
        fixture = next((item for item in SEEDED_DOCUMENTS if item.id == document_id), None)
        if fixture is not None:
            return fixture
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE id = ?", (document_id,)
            ).fetchone()
        if row is None:
            raise ApiError(404, "document_not_found", "The requested document was not found.")
        return self._row_to_document(row)

    def create_document(
        self,
        *,
        staged_file: Path,
        filename: str,
        media_type: str,
        size_bytes: int,
        sha256: str,
        metadata: DocumentCreate,
    ) -> DocumentMetadata:
        safe_filename = self.validate_upload_identity(filename, media_type)
        extension = PurePath(safe_filename).suffix.lower()
        document_id = f"upload-{uuid4()}"
        stored_filename = f"{uuid4()}{extension}"
        destination = self._safe_upload_path(stored_filename)
        now = datetime.now(timezone.utc)
        title = metadata.title or self._title_from_filename(safe_filename)

        with self._write_lock:
            os.replace(staged_file, destination)
            try:
                with self._connect() as connection:
                    connection.execute(
                        """
                        INSERT INTO documents (
                            id, title, filename, stored_filename, media_type, size_bytes,
                            sha256, uploaded_at, updated_at, category, issuer, version,
                            effective_date, regulatory_status, tags_json, notes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            document_id,
                            title,
                            safe_filename,
                            stored_filename,
                            media_type,
                            size_bytes,
                            sha256,
                            now.isoformat(),
                            now.isoformat(),
                            metadata.category.value,
                            metadata.issuer,
                            metadata.version,
                            metadata.effective_date.isoformat()
                            if metadata.effective_date
                            else None,
                            metadata.regulatory_status.value,
                            json.dumps(metadata.tags, ensure_ascii=False),
                            metadata.notes,
                        ),
                    )
            except Exception:
                destination.unlink(missing_ok=True)
                raise
        return self.get_document(document_id)

    def update_document(
        self, document_id: str, update: DocumentUpdate
    ) -> DocumentMetadata:
        self._ensure_mutable(document_id)
        changes = update.model_dump(exclude_unset=True)
        if not changes:
            return self.get_document(document_id)

        column_values: dict[str, object] = {}
        for field, value in changes.items():
            if isinstance(value, (DocumentCategory, RegulatoryStatus)):
                column_values[field] = value.value
            elif isinstance(value, date):
                column_values[field] = value.isoformat()
            elif field == "tags":
                column_values["tags_json"] = json.dumps(value or [], ensure_ascii=False)
            else:
                column_values[field] = value
        column_values["updated_at"] = datetime.now(timezone.utc).isoformat()

        assignments = ", ".join(f"{column} = ?" for column in column_values)
        values = [*column_values.values(), document_id]
        with self._write_lock, self._connect() as connection:
            cursor = connection.execute(
                f"UPDATE documents SET {assignments} WHERE id = ?", values
            )
            if cursor.rowcount == 0:
                raise ApiError(404, "document_not_found", "The requested document was not found.")
        return self.get_document(document_id)

    def delete_document(self, document_id: str) -> None:
        self._ensure_mutable(document_id)
        with self._write_lock, self._connect() as connection:
            row = connection.execute(
                "SELECT stored_filename FROM documents WHERE id = ?", (document_id,)
            ).fetchone()
            if row is None:
                raise ApiError(404, "document_not_found", "The requested document was not found.")
            file_path = self._safe_upload_path(row["stored_filename"])
            staged_delete = self.temp_dir / f"delete-{uuid4()}"
            if file_path.exists():
                os.replace(file_path, staged_delete)
            try:
                connection.execute("DELETE FROM documents WHERE id = ?", (document_id,))
                connection.commit()
            except Exception:
                if staged_delete.exists():
                    os.replace(staged_delete, file_path)
                raise
            staged_delete.unlink(missing_ok=True)

    def content_path(self, document_id: str) -> tuple[DocumentMetadata, Path]:
        self._ensure_mutable(document_id)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE id = ?", (document_id,)
            ).fetchone()
        if row is None:
            raise ApiError(404, "document_not_found", "The requested document was not found.")
        path = self._safe_upload_path(row["stored_filename"])
        if not path.is_file():
            raise ApiError(409, "document_content_missing", "The stored document file is missing.")
        return self._row_to_document(row), path

    def create_staging_file(self) -> tuple[BinaryIO, Path]:
        handle = tempfile.NamedTemporaryFile(
            mode="w+b", prefix="upload-", suffix=".tmp", dir=self.temp_dir, delete=False
        )
        return handle, Path(handle.name)

    @staticmethod
    def validate_upload_identity(filename: str, supplied_media_type: str | None) -> str:
        safe_filename = PurePath(filename).name.strip()
        extension = PurePath(safe_filename).suffix.lower()
        if not safe_filename or extension not in ALLOWED_UPLOADS:
            raise ApiError(
                415,
                "unsupported_file_type",
                "Only PDF, DOCX, and TXT documents are accepted.",
            )
        expected_media_type = ALLOWED_UPLOADS[extension]
        accepted_types = {None, "", "application/octet-stream", expected_media_type}
        if supplied_media_type not in accepted_types:
            raise ApiError(
                415,
                "unsupported_media_type",
                f"The content type does not match the {extension} file extension.",
            )
        return safe_filename

    def _safe_upload_path(self, stored_filename: str) -> Path:
        path = (self.upload_dir / PurePath(stored_filename).name).resolve()
        if path.parent != self.upload_dir:
            raise ApiError(409, "invalid_storage_path", "The stored file path is invalid.")
        return path

    @staticmethod
    def _title_from_filename(filename: str) -> str:
        return PurePath(filename).stem.replace("_", " ").replace("-", " ").strip()

    @staticmethod
    def _ensure_mutable(document_id: str) -> None:
        if document_id.startswith("demo-"):
            raise ApiError(
                403,
                "read_only_document",
                "Synthetic demo documents are read-only.",
            )

    @staticmethod
    def _row_to_document(row: sqlite3.Row) -> DocumentMetadata:
        return DocumentMetadata(
            id=row["id"],
            title=row["title"],
            filename=row["filename"],
            media_type=row["media_type"],
            size_bytes=row["size_bytes"],
            sha256=row["sha256"],
            uploaded_at=datetime.fromisoformat(row["uploaded_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            source="user_upload",
            status="not_indexed",
            category=DocumentCategory(row["category"]),
            issuer=row["issuer"],
            version=row["version"],
            effective_date=date.fromisoformat(row["effective_date"])
            if row["effective_date"]
            else None,
            regulatory_status=RegulatoryStatus(row["regulatory_status"]),
            tags=json.loads(row["tags_json"]),
            notes=row["notes"],
            fictional=False,
            has_file=True,
        )


def parse_tags(value: str | None) -> list[str]:
    if not value:
        return []
    return DocumentCreate.normalize_tags(value.split(","))


def stream_upload_to_stage(
    *,
    source: BinaryIO,
    destination: BinaryIO,
) -> tuple[int, str]:
    size_bytes = 0
    digest = hashlib.sha256()
    while chunk := source.read(UPLOAD_CHUNK_BYTES):
        size_bytes += len(chunk)
        if size_bytes > MAX_UPLOAD_BYTES:
            raise ApiError(413, "file_too_large", "The uploaded document exceeds the 20 MB limit.")
        digest.update(chunk)
        destination.write(chunk)
    if size_bytes == 0:
        raise ApiError(400, "empty_file", "The uploaded document is empty.")
    destination.flush()
    os.fsync(destination.fileno())
    return size_bytes, digest.hexdigest()


class MockChatService:
    """Returns deterministic fixture-backed answers until a real RAG service is added."""

    def answer(self, request: ChatRequest) -> ChatResponse:
        normalized = request.question.casefold()
        conversation_id = request.conversation_id or uuid4()

        if self._contains(normalized, "conflict", "inconsisten", "mâu thuẫn", "xung đột"):
            return ChatResponse(
                answer=(
                    "The demo corpus contains a potential inconsistency: the customer data "
                    "standard requires access logging for retained records, while the AML "
                    "procedure describes analyst evidence without explicitly naming that log. "
                    "A compliance owner should confirm whether the broader logging rule applies."
                ),
                citations=[CITATIONS["data"], CITATIONS["aml"]],
                warnings=[
                    RegulatoryWarning(
                        code="potential_conflict",
                        title="Potential policy conflict",
                        message=(
                            "The mock comparison found overlapping requirements with different "
                            "levels of specificity. Human review is required."
                        ),
                        severity="warning",
                    )
                ],
                conversation_id=conversation_id,
            )

        if self._contains(
            normalized,
            "latest",
            "version",
            "amend",
            "supersed",
            "replace",
            "mới nhất",
            "sửa đổi",
            "thay thế",
        ):
            return ChatResponse(
                answer=(
                    "For this demo, Retail Lending Policy version 2.1 is the current policy, "
                    "effective 15 January 2026. The later Risk Classification Circular changes "
                    "only the quantitative test in clause 4.2; it does not replace the policy's "
                    "remaining approval requirements."
                ),
                citations=[CITATIONS["lending"], CITATIONS["risk"]],
                warnings=[
                    RegulatoryWarning(
                        code="partial_supersession",
                        title="Partial supersession",
                        message=(
                            "Only the cited quantitative criteria are replaced. Other clauses "
                            "remain effective in this fictional example."
                        ),
                        severity="info",
                    )
                ],
                conversation_id=conversation_id,
            )

        if self._contains(normalized, "aml", "alert", "money laundering", "rửa tiền"):
            return ChatResponse(
                answer=(
                    "The demo AML procedure requires high-risk alerts to receive a documented "
                    "analyst review and escalation to the AML duty manager within the defined "
                    "review window. The prototype does not determine a real legal deadline."
                ),
                citations=[CITATIONS["aml"]],
                conversation_id=conversation_id,
            )

        if self._contains(
            normalized, "data", "privacy", "retention", "customer", "dữ liệu", "khách hàng"
        ):
            return ChatResponse(
                answer=(
                    "The fictional customer data standard limits retention to an approved "
                    "business or regulatory period and requires access to retained records to "
                    "be logged. A real answer would require retrieval from the bank's current "
                    "authoritative documents."
                ),
                citations=[CITATIONS["data"]],
                conversation_id=conversation_id,
            )

        return ChatResponse(
            answer=(
                "This interface is running in deterministic demo mode. The closest sample "
                "material is the Demo Retail Lending Policy, which requires committee review "
                "above the delegated approval threshold. Connect a retrieval pipeline before "
                "using this application with real banking documents."
            ),
            citations=[CITATIONS["lending"]],
            warnings=[
                RegulatoryWarning(
                    code="mock_fallback",
                    title="Demo response",
                    message="No real retrieval or language model was used for this answer.",
                    severity="info",
                )
            ],
            conversation_id=conversation_id,
        )

    @staticmethod
    def _contains(value: str, *terms: str) -> bool:
        return any(term in value for term in terms)
