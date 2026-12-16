"""Bridge a stdio-only ACP agent to the editor's local MCP tools."""

import asyncio
import sys
from urllib.parse import urlsplit

from httpx import AsyncClient
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client
from mcp.server import Server
from mcp.server.stdio import stdio_server


async def serve(url: str) -> None:
    """Expose the editor's MCP tools over stdio for the lifetime of the client."""
    endpoint = urlsplit(url)
    if endpoint.scheme != "http" or endpoint.hostname != "127.0.0.1" or endpoint.username is not None:
        msg = "The MCP bridge requires a loopback HTTP endpoint."
        raise ValueError(msg)
    async with (
        AsyncClient(trust_env=False) as http,
        streamable_http_client(url, http_client=http) as (read, write, _),
        ClientSession(read, write) as upstream,
        stdio_server() as (stdin, stdout),
    ):
        info = await upstream.initialize()
        server = Server("sphinx-inline-editor", instructions=info.instructions)

        @server.list_tools()
        async def list_tools() -> list[types.Tool]:
            # FastMCP exposes all of the editor's tools in one response.
            return (await upstream.list_tools()).tools

        @server.call_tool(validate_input=False)
        async def call_tool(name: str, arguments: dict) -> types.CallToolResult:
            return await upstream.call_tool(name, arguments)

        await server.run(stdin, stdout, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(serve(sys.argv[1]))
