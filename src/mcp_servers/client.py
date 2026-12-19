"""Session-bound MCP calls. Stateless tools still use config.load_tools."""

from typing import Any
from uuid import uuid4

from langchain_core.tools import ToolException
from langchain_mcp_adapters.tools import load_mcp_tools

from src.mcp_servers.config import get_client, require_tools
from src.mcp_servers.response import normalize_response


async def invoke_session_tool(
    server_name: str, tool_name: str, arguments: dict, *, structured: bool = False
) -> Any:
    """Invoke under the caller's timeout. Structured calls return a ToolResponse."""
    async with get_client().session(server_name) as session:
        tools = {tool.name: tool for tool in await load_mcp_tools(session)}
        if tool_name in tools:
            tool = tools[tool_name]
            if not structured:
                return await tool.ainvoke(arguments)

            # LangChain retains the artifact and error status only for tool calls.
            call = {"type": "tool_call", "name": tool_name, "args": arguments, "id": str(uuid4())}
            try:
                message = await tool.ainvoke(call)
            except ToolException as exc:
                return normalize_response(exc)
            return normalize_response(message)

    # Raise outside the MCP task group so the caller sees the missing tool
    # and available names directly, without an enclosing ExceptionGroup.
    require_tools(server_name, tools, tool_name)
