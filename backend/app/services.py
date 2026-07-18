from datetime import datetime, timezone
from pathlib import PurePath
from threading import Lock
from uuid import uuid4

from backend.app.fixtures import CITATIONS, SEEDED_DOCUMENTS
from backend.app.models import (
    ChatRequest,
    ChatResponse,
    DocumentMetadata,
    RegulatoryWarning,
)


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_UPLOADS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
}


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


class InMemoryDocumentStore:
    """Stores fixture and upload metadata only; uploaded bytes are never retained."""

    def __init__(self) -> None:
        self._uploads: list[DocumentMetadata] = []
        self._lock = Lock()

    def list_documents(self) -> list[DocumentMetadata]:
        with self._lock:
            return [*SEEDED_DOCUMENTS, *self._uploads]

    def register_upload(
        self,
        *,
        filename: str,
        supplied_media_type: str | None,
        size_bytes: int,
    ) -> DocumentMetadata:
        safe_filename = PurePath(filename).name.strip()
        extension = PurePath(safe_filename).suffix.lower()

        if not safe_filename or extension not in ALLOWED_UPLOADS:
            raise ApiError(
                415,
                "unsupported_file_type",
                "Only PDF, DOCX, and TXT documents are accepted.",
            )
        if size_bytes <= 0:
            raise ApiError(400, "empty_file", "The uploaded document is empty.")
        if size_bytes > MAX_UPLOAD_BYTES:
            raise ApiError(
                413,
                "file_too_large",
                "The uploaded document exceeds the 20 MB limit.",
            )

        expected_media_type = ALLOWED_UPLOADS[extension]
        accepted_supplied_types = {None, "", "application/octet-stream", expected_media_type}
        if supplied_media_type not in accepted_supplied_types:
            raise ApiError(
                415,
                "unsupported_media_type",
                f"The content type does not match the {extension} file extension.",
            )

        now = datetime.now(timezone.utc)
        document = DocumentMetadata(
            id=f"upload-{uuid4()}",
            title=PurePath(safe_filename).stem.replace("_", " ").replace("-", " ").strip(),
            filename=safe_filename,
            media_type=expected_media_type,
            size_bytes=size_bytes,
            uploaded_at=now,
            source="user_upload",
            status="not_indexed",
        )
        with self._lock:
            self._uploads.append(document)
        return document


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

        if self._contains(normalized, "data", "privacy", "retention", "customer", "dữ liệu", "khách hàng"):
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
