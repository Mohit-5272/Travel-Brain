"""
Helpers for calling async MCP tools from the synchronous graph nodes.

app.py applies nest_asyncio, which is what makes asyncio.run() safe to
call from inside FastAPI's already-running event loop.
"""

import asyncio
import json
from collections.abc import Coroutine
from typing import Any, TypeVar

T = TypeVar("T")


def run_async(coroutine: Coroutine[Any, Any, T]) -> T:
    """Run a coroutine to completion from synchronous code."""

    return asyncio.run(coroutine)


def bump_llm_calls(state: Any, count: int = 1) -> int:
    """Return this node's LLM call increment.

    llm_calls uses operator.add as its LangGraph reducer, so LangGraph
    automatically adds this value to the running total. Each node must
    return ONLY its own increment (not state total + count) to avoid
    double-counting in a parallel graph.
    """
    return count


def truncate(value: Any, limit: int) -> str:
    """Stringify a tool payload and clip it so prompts stay within budget."""

    return str(value)[:limit]


def unwrap(mcp_result: Any) -> Any:
    """
    Unwrap MCP tool results that return [{'type': 'text', 'text': '...'}] format.
    
    - If the result is a list with text blocks, join them and try to parse as JSON
    - If parsing succeeds, return the parsed dict/list
    - Otherwise return the joined text
    - If input is already a dict/list, return as-is
    """
    if isinstance(mcp_result, (dict, list)) and not (
        isinstance(mcp_result, list) and 
        len(mcp_result) > 0 and 
        isinstance(mcp_result[0], dict) and 
        mcp_result[0].get('type') == 'text'
    ):
        return mcp_result
    
    # Handle string input
    if isinstance(mcp_result, str):
        try:
            return json.loads(mcp_result)
        except (json.JSONDecodeError, ValueError):
            return mcp_result
    
    # Handle [{'type': 'text', 'text': '...'}, ...] format
    if isinstance(mcp_result, list):
        texts = []
        for item in mcp_result:
            if isinstance(item, dict) and item.get('type') == 'text':
                texts.append(item.get('text', ''))
        
        if texts:
            joined = '\n\n'.join(texts)
            try:
                return json.loads(joined)
            except (json.JSONDecodeError, ValueError):
                return joined
    
    return mcp_result
