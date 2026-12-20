import json
import logging
from typing import Any, Dict
from fastapi import HTTPException

from src.config.config import config
from src.core.generator import Generator
from src.models.invoice import Invoice
from .prompt_builder import build_prompt

logger = logging.getLogger(__name__)


def _get_extract_invoice_tool() -> Dict[str, Any]:
    """Builds a single function tool schema aligned with the Invoice model."""
    return {
        "type": "function",
        "function": {
            "name": "extract_invoice",
            "description": (
                "Extract invoice fields from the provided document and return "
                "a complete structured payload."
            ),
            "parameters": Invoice.model_json_schema(),
        },
    }


def _extract_invoice_data_from_response(response: Any) -> Dict[str, Any]:
    """Parses tool-call arguments first, then falls back to raw JSON content."""
    if isinstance(response, dict):
        tool_calls = response.get("tool_calls") or []
        for tool_call in tool_calls:
            function = tool_call.get("function") or {}
            if function.get("name") != "extract_invoice":
                continue

            arguments = function.get("arguments")
            if isinstance(arguments, dict):
                return arguments
            if isinstance(arguments, str) and arguments.strip():
                return json.loads(arguments)

        content = response.get("content", "")
    else:
        content = response

    if isinstance(content, str) and content.strip():
        return json.loads(content)

    raise ValueError("No parseable invoice payload found in model response")


async def extract_document(
    file_content: bytes, content_type: str = "application/octet-stream"
) -> Invoice:
    # 1. Build Prompt (Multimodal - pass file directly)
    messages = build_prompt(file_content, content_type)

    # 2. Call Generator
    generator = Generator(config)
    tools = [_get_extract_invoice_tool()]
    tool_choice = {"type": "function", "function": {"name": "extract_invoice"}}

    try:
        response = await generator.generate(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            temperature=0,
        )
    except Exception as e:
        logger.error(f"Generation failed: {type(e).__name__}: {repr(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"LLM Generation failed: {type(e).__name__}: {str(e)}",
        )

    # 3. Parse Response
    try:
        data = _extract_invoice_data_from_response(response)
        return Invoice(**data)
    except Exception as e:
        logger.error(f"Validation failed: {type(e).__name__}: {repr(e)}")
        logger.error(f"Raw LLM response: {response}")
        raise HTTPException(
            status_code=500,
            detail=f"Data validation failed: {type(e).__name__}: {str(e)}",
        )
