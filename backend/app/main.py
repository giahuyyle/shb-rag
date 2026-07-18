from collections.abc import AsyncIterator

from fastapi import FastAPI, File, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.app.models import (
    ChatRequest,
    ChatResponse,
    DocumentListResponse,
    DocumentMetadata,
    ErrorResponse,
    HealthResponse,
)
from backend.app.services import (
    MAX_UPLOAD_BYTES,
    ApiError,
    InMemoryDocumentStore,
    MockChatService,
)


UPLOAD_CHUNK_BYTES = 1024 * 1024


def create_app(
    *,
    document_store: InMemoryDocumentStore | None = None,
    chat_service: MockChatService | None = None,
) -> FastAPI:
    store = document_store or InMemoryDocumentStore()
    chat = chat_service or MockChatService()

    application = FastAPI(
        title="SHB RAG Interface Prototype",
        version="0.1.0",
        description=(
            "A metadata-only, deterministic prototype. All included documents and answers "
            "are fictional and must not be used for compliance decisions."
        ),
        contact={"name": "RAG Prototype Team"},
    )

    @application.exception_handler(ApiError)
    async def api_error_handler(_, exc: ApiError) -> JSONResponse:
        payload = ErrorResponse(
            error={"code": exc.code, "message": exc.message, "details": []}
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump(mode="json"))

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(_, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(part) for part in error["loc"]),
                "message": error["msg"],
                "type": error["type"],
            }
            for error in exc.errors()
        ]
        payload = ErrorResponse(
            error={
                "code": "validation_error",
                "message": "The request could not be validated.",
                "details": details,
            }
        )
        return JSONResponse(status_code=422, content=payload.model_dump(mode="json"))

    @application.get("/health", response_model=HealthResponse, tags=["System"])
    async def health() -> HealthResponse:
        return HealthResponse()

    @application.post(
        "/api/v1/chat",
        response_model=ChatResponse,
        responses={422: {"model": ErrorResponse}},
        tags=["Chat"],
    )
    async def create_chat_response(request: ChatRequest) -> ChatResponse:
        return chat.answer(request)

    @application.get(
        "/api/v1/documents",
        response_model=DocumentListResponse,
        tags=["Document administration"],
    )
    async def list_documents() -> DocumentListResponse:
        documents = store.list_documents()
        return DocumentListResponse(documents=documents, total=len(documents))

    @application.post(
        "/api/v1/documents",
        response_model=DocumentMetadata,
        status_code=201,
        responses={400: {"model": ErrorResponse}, 413: {"model": ErrorResponse}, 415: {"model": ErrorResponse}},
        tags=["Document administration"],
        summary="Register document metadata (content is discarded)",
    )
    async def register_document(file: UploadFile = File(...)) -> DocumentMetadata:
        size_bytes = 0
        try:
            async for chunk in _read_upload(file):
                size_bytes += len(chunk)
                if size_bytes > MAX_UPLOAD_BYTES:
                    raise ApiError(
                        413,
                        "file_too_large",
                        "The uploaded document exceeds the 20 MB limit.",
                    )
        finally:
            await file.close()

        return store.register_upload(
            filename=file.filename or "",
            supplied_media_type=file.content_type,
            size_bytes=size_bytes,
        )

    return application


async def _read_upload(file: UploadFile) -> AsyncIterator[bytes]:
    while chunk := await file.read(UPLOAD_CHUNK_BYTES):
        yield chunk


app = create_app()

