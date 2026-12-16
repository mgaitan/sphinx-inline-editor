import asyncio
import json
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


@asynccontextmanager
async def connect(server):
    if server.get("type") == "http":
        async with streamable_http_client(server["url"]) as (read, write, _), ClientSession(read, write) as session:
            yield session
    else:
        params = StdioServerParameters(command=server["command"], args=server["args"])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            yield session


async def prompt(server, text):
    match = re.search(r"thread ([a-f0-9]{32})", text)
    assert match is not None
    comment_id = match[1]
    async with connect(server) as session:
        await session.initialize()
        tools = {tool.name for tool in (await session.list_tools()).tools}
        assert {"read_context", "reply_to_comment", "propose_edit"} <= tools
        context = await session.call_tool("read_context", {"comment_id": comment_id})
        assert not context.isError
        source = context.structuredContent
        assert source is not None
        thread = source["comment"]
        message = thread["replies"][-1]["message"] if thread["replies"] else thread["message"]
        if not thread["replies"]:
            proposal = await session.call_tool(
                "propose_edit",
                {
                    "comment_id": comment_id,
                    "revision": source["revision"],
                    "markdown": source["markdown"].replace("Read the current", "Review the new"),
                    "summary": "Clarify the steps",
                },
            )
            assert not proposal.isError
        response = await session.call_tool(
            "reply_to_comment", {"comment_id": comment_id, "message": f"Heard: {message}"}
        )
        assert not response.isError


async def serve(transport, log):
    server = None
    for line in sys.stdin:
        request = json.loads(line)
        method = request["method"]
        params = request["params"]
        log.write(json.dumps([method, params]) + "\n")
        log.flush()
        if method == "initialize":
            result = {"protocolVersion": 1, "agentCapabilities": {"mcpCapabilities": {"http": transport == "http"}}}
        elif method == "session/new":
            assert Path(params["cwd"]) == Path.cwd()
            (server,) = params["mcpServers"]
            assert server.get("type", "stdio") == transport
            result = {"sessionId": "test-session"}
        else:
            assert method == "session/prompt"
            assert params["sessionId"] == "test-session"
            await prompt(server, params["prompt"][0]["text"])
            result = {"stopReason": "end_turn"}
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    with Path(sys.argv[2]).open("a", encoding="utf-8") as audit:
        asyncio.run(serve(sys.argv[1], audit))
