from typing import Any


def admin_url(base_url: str) -> str:
    return f"{base_url.rstrip('/')}/admin"


def citation_heading(citation: dict[str, Any], position: int) -> str:
    version = citation.get("version", "unknown")
    clause = citation.get("clause", "not specified")
    title = citation.get("title", "Untitled document")
    return f"[{position}] {title} · v{version} · Clause {clause}"


def citation_metadata(citation: dict[str, Any]) -> str:
    parts = [f"Effective {citation.get('effective_date', 'unknown')}"]
    if citation.get("page"):
        parts.append(f"Page {citation['page']}")
    parts.append(f"Document ID: {citation.get('document_id', 'unknown')}")
    return " · ".join(parts)


def document_summary(payload: dict[str, Any]) -> tuple[int, int]:
    documents = payload.get("documents", [])
    indexed = sum(document.get("status") == "available_mock" for document in documents)
    pending = sum(document.get("status") == "not_indexed" for document in documents)
    return indexed, pending
