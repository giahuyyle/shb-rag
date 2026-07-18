from typing import Any
from uuid import UUID

import httpx


class ApiClientError(Exception):
    def __init__(self, message: str, *, code: str = "api_unavailable", retryable: bool = True) -> None:
        self.message = message
        self.code = code
        self.retryable = retryable
        super().__init__(message)


class RagApiClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout_seconds,
            transport=transport,
            headers={"User-Agent": "shb-rag-streamlit/0.1.0"},
        )

    @property
    def docs_url(self) -> str:
        return f"{self.base_url}/docs"

    def close(self) -> None:
        self._client.close()

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def list_documents(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/documents")

    def chat(self, question: str, conversation_id: UUID | str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"question": question}
        if conversation_id is not None:
            payload["conversation_id"] = str(conversation_id)
        return self._request("POST", "/api/v1/chat", json=payload)

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            raise ApiClientError(
                "The knowledge service timed out. Please try again.",
                code="timeout",
            ) from exc
        except httpx.HTTPError as exc:
            raise ApiClientError(
                "The knowledge service is unavailable. Check that FastAPI is running.",
                code="api_unavailable",
            ) from exc

        if response.is_error:
            message = "The knowledge service could not complete the request."
            code = "api_error"
            try:
                error = response.json().get("error", {})
                message = error.get("message", message)
                code = error.get("code", code)
            except (ValueError, AttributeError):
                pass
            raise ApiClientError(
                message,
                code=code,
                retryable=response.status_code >= 500,
            )

        try:
            return response.json()
        except ValueError as exc:
            raise ApiClientError(
                "The knowledge service returned an invalid response.",
                code="invalid_response",
            ) from exc

