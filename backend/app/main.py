import secrets
from datetime import date
from pathlib import Path, PurePath
from typing import Annotated
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, File, Form, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from backend.app.config import AppSettings
from backend.app.models import (
    ChatRequest,
    ChatResponse,
    DocumentCategory,
    DocumentCreate,
    DocumentListResponse,
    DocumentMetadata,
    DocumentUpdate,
    ErrorResponse,
    HealthResponse,
    RegulatoryStatus,
)
from backend.app.services import (
    ALLOWED_UPLOADS,
    ApiError,
    MockChatService,
    SQLiteDocumentStore,
    parse_tags,
    stream_upload_to_stage,
)


APP_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"


def create_app(
    *,
    settings: AppSettings | None = None,
    document_store: SQLiteDocumentStore | None = None,
    chat_service: MockChatService | None = None,
) -> FastAPI:
    resolved_settings = settings or AppSettings.from_environment()
    store = document_store or SQLiteDocumentStore(resolved_settings.data_dir)
    chat = chat_service or MockChatService()
    security = HTTPBasic(auto_error=False)
    templates = Jinja2Templates(directory=TEMPLATE_DIR)
    templates.env.filters["filesize"] = _format_file_size
    templates.env.filters["taglist"] = lambda tags: ", ".join(tags)

    application = FastAPI(
        title="SHB RAG Interface Prototype",
        version="0.2.0",
        description=(
            "A persistent local-document administration prototype. Chat answers and bundled "
            "demo documents remain fictional and must not be used for compliance decisions."
        ),
        contact={"name": "RAG Prototype Team"},
    )
    application.mount(
        "/admin-static", StaticFiles(directory=STATIC_DIR), name="admin_static"
    )

    def require_admin(
        credentials: Annotated[HTTPBasicCredentials | None, Depends(security)],
    ) -> None:
        if not resolved_settings.admin_configured:
            raise ApiError(
                503,
                "admin_not_configured",
                "Set ADMIN_USERNAME and ADMIN_PASSWORD to enable document administration.",
            )
        assert resolved_settings.admin_username is not None
        assert resolved_settings.admin_password is not None
        valid_username = credentials is not None and secrets.compare_digest(
            credentials.username.encode("utf-8"),
            resolved_settings.admin_username.encode("utf-8"),
        )
        valid_password = credentials is not None and secrets.compare_digest(
            credentials.password.encode("utf-8"),
            resolved_settings.admin_password.encode("utf-8"),
        )
        if not (valid_username and valid_password):
            raise ApiError(
                401,
                "admin_auth_required",
                "Valid administrator credentials are required.",
                headers={"WWW-Authenticate": 'Basic realm="SHB Document Admin"'},
            )

    AdminDependency = Annotated[None, Depends(require_admin)]

    @application.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError) -> Response:
        if request.url.path.startswith("/admin"):
            return templates.TemplateResponse(
                request=request,
                name="admin/error.html",
                context={"status_code": exc.status_code, "message": exc.message},
                status_code=exc.status_code,
                headers=exc.headers,
            )
        payload = ErrorResponse(
            error={"code": exc.code, "message": exc.message, "details": []}
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=payload.model_dump(mode="json"),
            headers=exc.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> Response:
        details = [
            {
                "field": ".".join(str(part) for part in error["loc"]),
                "message": error["msg"],
                "type": error["type"],
            }
            for error in exc.errors()
        ]
        if request.url.path.startswith("/admin"):
            return templates.TemplateResponse(
                request=request,
                name="admin/error.html",
                context={
                    "status_code": 422,
                    "message": "The submitted form contains invalid values.",
                    "details": details,
                },
                status_code=422,
            )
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
        tags=["Documents"],
    )
    async def list_documents(
        search: str | None = Query(default=None, max_length=255),
        category: DocumentCategory | None = None,
        regulatory_status: RegulatoryStatus | None = None,
    ) -> DocumentListResponse:
        documents = store.list_documents(
            search=search,
            category=category,
            regulatory_status=regulatory_status,
        )
        return DocumentListResponse(documents=documents, total=len(documents))

    @application.get(
        "/api/v1/documents/{document_id}",
        response_model=DocumentMetadata,
        tags=["Documents"],
    )
    async def get_document(document_id: str) -> DocumentMetadata:
        return store.get_document(document_id)

    @application.post(
        "/api/v1/documents",
        response_model=DocumentMetadata,
        status_code=201,
        tags=["Document administration"],
        summary="Persist a local document and its metadata",
    )
    async def register_document(
        _: AdminDependency,
        file: UploadFile = File(...),
        title: str | None = Form(default=None, max_length=255),
        category: DocumentCategory = Form(default=DocumentCategory.OTHER),
        issuer: str | None = Form(default=None, max_length=255),
        version: str | None = Form(default=None, max_length=64),
        effective_date: date | None = Form(default=None),
        regulatory_status: RegulatoryStatus = Form(default=RegulatoryStatus.UNKNOWN),
        tags: str = Form(default=""),
        notes: str | None = Form(default=None, max_length=2_000),
    ) -> DocumentMetadata:
        metadata = DocumentCreate(
            title=title,
            category=category,
            issuer=issuer,
            version=version,
            effective_date=effective_date,
            regulatory_status=regulatory_status,
            tags=parse_tags(tags),
            notes=notes,
        )
        return await _persist_upload(store, file, metadata)

    @application.patch(
        "/api/v1/documents/{document_id}",
        response_model=DocumentMetadata,
        tags=["Document administration"],
    )
    async def update_document(
        document_id: str, update: DocumentUpdate, _: AdminDependency
    ) -> DocumentMetadata:
        return store.update_document(document_id, update)

    @application.delete(
        "/api/v1/documents/{document_id}",
        status_code=204,
        tags=["Document administration"],
    )
    async def delete_document(document_id: str, _: AdminDependency) -> Response:
        store.delete_document(document_id)
        return Response(status_code=204)

    @application.get(
        "/api/v1/documents/{document_id}/content",
        tags=["Document administration"],
    )
    async def download_document(document_id: str, _: AdminDependency) -> FileResponse:
        document, path = store.content_path(document_id)
        return FileResponse(path, media_type=document.media_type, filename=document.filename)

    @application.get("/admin", response_class=HTMLResponse, include_in_schema=False)
    async def admin_dashboard(
        request: Request,
        _: AdminDependency,
        search: str | None = Query(default=None, max_length=255),
        category: DocumentCategory | None = None,
        regulatory_status: RegulatoryStatus | None = None,
        notice: str | None = None,
        error: str | None = None,
    ) -> HTMLResponse:
        filtered = store.list_documents(
            search=search,
            category=category,
            regulatory_status=regulatory_status,
        )
        all_documents = store.list_documents()
        return templates.TemplateResponse(
            request=request,
            name="admin/index.html",
            context={
                "uploads": [item for item in filtered if item.source == "user_upload"],
                "fixtures": [item for item in filtered if item.source == "seeded_fixture"],
                "upload_count": sum(item.source == "user_upload" for item in all_documents),
                "fixture_count": sum(item.source == "seeded_fixture" for item in all_documents),
                "pending_count": sum(item.status == "not_indexed" for item in all_documents),
                "categories": list(DocumentCategory),
                "statuses": list(RegulatoryStatus),
                "selected_category": category.value if category else "",
                "selected_status": regulatory_status.value if regulatory_status else "",
                "search": search or "",
                "notice": notice,
                "error": error,
                "chat_url": resolved_settings.chat_url,
            },
        )

    @application.post("/admin/documents", include_in_schema=False)
    async def admin_register_document(
        _: AdminDependency,
        file: UploadFile = File(...),
        title: str | None = Form(default=None, max_length=255),
        category: DocumentCategory = Form(default=DocumentCategory.OTHER),
        issuer: str | None = Form(default=None, max_length=255),
        version: str | None = Form(default=None, max_length=64),
        effective_date: date | None = Form(default=None),
        regulatory_status: RegulatoryStatus = Form(default=RegulatoryStatus.UNKNOWN),
        tags: str = Form(default=""),
        notes: str | None = Form(default=None, max_length=2_000),
    ) -> RedirectResponse:
        try:
            document = await _persist_upload(
                store,
                file,
                DocumentCreate(
                    title=title,
                    category=category,
                    issuer=issuer,
                    version=version,
                    effective_date=effective_date,
                    regulatory_status=regulatory_status,
                    tags=parse_tags(tags),
                    notes=notes,
                ),
            )
        except ApiError as exc:
            return _admin_redirect(error=exc.message)
        return _admin_redirect(notice=f"{document.title} was uploaded successfully.")

    @application.get(
        "/admin/documents/{document_id}/edit",
        response_class=HTMLResponse,
        include_in_schema=False,
    )
    async def admin_edit_page(
        request: Request, document_id: str, _: AdminDependency
    ) -> HTMLResponse:
        document = store.get_document(document_id)
        if document.fictional:
            raise ApiError(403, "read_only_document", "Synthetic demo documents are read-only.")
        return templates.TemplateResponse(
            request=request,
            name="admin/edit.html",
            context={
                "document": document,
                "categories": list(DocumentCategory),
                "statuses": list(RegulatoryStatus),
                "chat_url": resolved_settings.chat_url,
            },
        )

    @application.post("/admin/documents/{document_id}/edit", include_in_schema=False)
    async def admin_update_document(
        document_id: str,
        _: AdminDependency,
        title: str = Form(..., min_length=1, max_length=255),
        category: DocumentCategory = Form(...),
        issuer: str | None = Form(default=None, max_length=255),
        version: str | None = Form(default=None, max_length=64),
        effective_date: date | None = Form(default=None),
        regulatory_status: RegulatoryStatus = Form(...),
        tags: str = Form(default=""),
        notes: str | None = Form(default=None, max_length=2_000),
    ) -> RedirectResponse:
        document = store.update_document(
            document_id,
            DocumentUpdate(
                title=title,
                category=category,
                issuer=issuer,
                version=version,
                effective_date=effective_date,
                regulatory_status=regulatory_status,
                tags=parse_tags(tags),
                notes=notes,
            ),
        )
        return _admin_redirect(notice=f"{document.title} was updated.")

    @application.get(
        "/admin/documents/{document_id}/delete",
        response_class=HTMLResponse,
        include_in_schema=False,
    )
    async def admin_delete_page(
        request: Request, document_id: str, _: AdminDependency
    ) -> HTMLResponse:
        document = store.get_document(document_id)
        if document.fictional:
            raise ApiError(403, "read_only_document", "Synthetic demo documents are read-only.")
        return templates.TemplateResponse(
            request=request,
            name="admin/delete.html",
            context={"document": document, "chat_url": resolved_settings.chat_url},
        )

    @application.post("/admin/documents/{document_id}/delete", include_in_schema=False)
    async def admin_delete_document(
        document_id: str, _: AdminDependency
    ) -> RedirectResponse:
        document = store.get_document(document_id)
        store.delete_document(document_id)
        return _admin_redirect(notice=f"{document.title} and its local file were deleted.")

    return application


async def _persist_upload(
    store: SQLiteDocumentStore,
    file: UploadFile,
    metadata: DocumentCreate,
) -> DocumentMetadata:
    safe_filename = store.validate_upload_identity(file.filename or "", file.content_type)
    canonical_media_type = ALLOWED_UPLOADS[PurePath(safe_filename).suffix.lower()]
    destination, staged_path = store.create_staging_file()
    try:
        size_bytes, sha256 = stream_upload_to_stage(
            source=file.file, destination=destination
        )
        destination.close()
        return store.create_document(
            staged_file=staged_path,
            filename=safe_filename,
            media_type=canonical_media_type,
            size_bytes=size_bytes,
            sha256=sha256,
            metadata=metadata,
        )
    finally:
        if not destination.closed:
            destination.close()
        staged_path.unlink(missing_ok=True)
        await file.close()


def _admin_redirect(*, notice: str | None = None, error: str | None = None) -> RedirectResponse:
    query = urlencode({key: value for key, value in {"notice": notice, "error": error}.items() if value})
    destination = f"/admin?{query}" if query else "/admin"
    return RedirectResponse(destination, status_code=303)


def _format_file_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


app = create_app()

