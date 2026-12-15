"""Managed MCP connection configuration for Datanic specialist agents."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

FUNCTIONS_PATH = "/api/2.0/mcp/functions/datanic/tools"
AI_SEARCH_PATH = "/api/2.0/mcp/vector-search/datanic/core"
GENIE_PATH_TEMPLATE = "/api/2.0/mcp/genie/{space_id}"


@dataclass(frozen=True)
class McpEndpoints:
    """Resolved workspace MCP endpoints without embedded credentials."""

    functions: str
    ai_search: str
    genie: str | None = None


def resolve_endpoints() -> McpEndpoints:
    """Build absolute Streamable HTTP endpoints from environment configuration."""
    host = os.getenv("DATABRICKS_HOST", "").rstrip("/")
    if not host:
        raise RuntimeError("DATABRICKS_HOST must be set to create managed MCP connections")
    genie_space_id = os.getenv("DATANIC_GENIE_SPACE_ID")
    return McpEndpoints(
        functions=f"{host}{os.getenv('DATANIC_FUNCTIONS_MCP_PATH', FUNCTIONS_PATH)}",
        ai_search=f"{host}{os.getenv('DATANIC_SEARCH_MCP_PATH', AI_SEARCH_PATH)}",
        genie=f"{host}{GENIE_PATH_TEMPLATE.format(space_id=genie_space_id)}" if genie_space_id else None,
    )


def build_mcp_servers(workspace_client: Any | None = None) -> dict[str, Any]:
    """Create unopened McpServer contexts for functions, search, and optional Genie."""
    from agents.mcp import MCPServerStreamableHttpParams
    from databricks_openai.agents.mcp_server import McpServer
    from databricks.sdk import WorkspaceClient

    endpoints = resolve_endpoints()
    client = workspace_client or WorkspaceClient()

    def server(name: str, url: str) -> Any:
        return McpServer(
            name=name,
            params=MCPServerStreamableHttpParams(url=url),
            workspace_client=client,
            cache_tools_list=True,
        )

    configured = {
        "functions": server("datanic-unity-catalog-functions", endpoints.functions),
        "ai_search": server("datanic-ai-search", endpoints.ai_search),
    }
    if endpoints.genie:
        configured["genie"] = server("datanic-genie-space", endpoints.genie)
    return configured


if __name__ == "__main__":
    print(resolve_endpoints())
