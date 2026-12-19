"""Normalize LangChain tool results without logging provider data."""

from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import ToolMessage
from langchain_core.tools import ToolException

from src.utils.async_utils import unwrap


@dataclass(frozen=True)
class ToolResponse:
    """Keep the SDK field names used by the existing provider validators."""

    isError: bool
    text: str = field(repr=False)
    structuredContent: dict | None = field(default=None, repr=False)

    @property
    def value(self) -> Any:
        """Return successful data only. Providers can classify errors separately."""
        if self.isError:
            return None
        if self.structuredContent is not None:
            return self.structuredContent
        return unwrap(self.text)


def normalize_response(message: ToolMessage | ToolException) -> ToolResponse:
    if isinstance(message, ToolException):
        return ToolResponse(isError=True, text=str(message))
    if message.status == "error":
        return ToolResponse(isError=True, text=str(message.text))

    artifact = message.artifact
    structured = artifact.get("structured_content") if isinstance(artifact, dict) else None
    return ToolResponse(
        isError=False,
        text=str(message.text),
        structuredContent=structured if isinstance(structured, dict) else None,
    )
