"""Expose the editorial review board through Streamable HTTP."""

from threading import Lock

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from starlette.concurrency import run_in_threadpool

from .review import Record, ReviewBoard

MCP_PATH = "/__editor/mcp"
READ_ONLY = ToolAnnotations(readOnlyHint=True)
INSTRUCTIONS = (
    "Read the current comment context before proposing an edit. "
    "Keep links and media intact. Propose a complete replacement for the displayed MyST fragment. "
    "Reply to the thread if anything needs clarification."
)


def create_mcp(  # noqa: C901 - the nested functions define separate MCP tool schemas
    reviews: ReviewBoard,
    lock: Lock,
    *,
    language: str = "en",
    name: str = "Sphinx Inline Editor",
    instructions: str = INSTRUCTIONS,
) -> FastMCP:
    """Create the review MCP so a host can register additional tools before mounting it."""
    mcp = FastMCP(
        name, instructions=instructions, streamable_http_path=MCP_PATH, stateless_http=True, json_response=True
    )

    def comments(doc: str) -> list[dict[str, str]]:
        with lock:
            return [{key: comment[key] for key in ("id", "doc", "message")} for comment in reviews.list_comments(doc)]

    def context(comment_id: str) -> Record:
        with lock:
            return reviews.context(comment_id)

    def propose(comment_id: str, revision: str, markdown: str, summary: str) -> Record:
        with lock:
            return reviews.propose(comment_id, revision, markdown, summary)

    def reply(comment_id: str, message: str, author: str) -> Record:
        with lock:
            return reviews.reply(comment_id, message, author)

    if language.startswith("es"):

        @mcp.tool(annotations=READ_ONLY, structured_output=True)
        async def listar_comentarios(articulo: str = "") -> list[dict[str, str]]:
            """Lista los comentarios abiertos. El artículo se indica con su ruta sin .md."""
            return await run_in_threadpool(comments, articulo)

        @mcp.tool(annotations=READ_ONLY, structured_output=True)
        async def leer_contexto(comentario_id: str) -> Record:
            """Lee el pasaje, su hilo y el MyST vigente con su revisión."""
            return await run_in_threadpool(context, comentario_id)

        @mcp.tool(structured_output=True)
        async def proponer_edicion(comentario_id: str, revision: str, markdown: str, resumen: str) -> Record:
            """Guarda una propuesta que reemplaza el fragmento MyST completo de leer_contexto."""
            return await run_in_threadpool(propose, comentario_id, revision, markdown, resumen)

        @mcp.tool(structured_output=True)
        async def responder_comentario(comentario_id: str, mensaje: str) -> Record:
            """Responde en el hilo del pasaje."""
            return await run_in_threadpool(reply, comentario_id, mensaje, "Agente")
    else:

        @mcp.tool(annotations=READ_ONLY, structured_output=True)
        async def list_comments(document: str = "") -> list[dict[str, str]]:
            """List open comments, optionally for a document path without .md."""
            return await run_in_threadpool(comments, document)

        @mcp.tool(annotations=READ_ONLY, structured_output=True)
        async def read_context(comment_id: str) -> Record:
            """Read the passage, thread, current MyST and its source revision."""
            return await run_in_threadpool(context, comment_id)

        @mcp.tool(structured_output=True)
        async def propose_edit(comment_id: str, revision: str, markdown: str, summary: str) -> Record:
            """Propose a replacement for the entire MyST fragment returned by read_context."""
            return await run_in_threadpool(propose, comment_id, revision, markdown, summary)

        @mcp.tool(structured_output=True)
        async def reply_to_comment(comment_id: str, message: str) -> Record:
            """Reply in the selected passage's thread."""
            return await run_in_threadpool(reply, comment_id, message, "Agent")

    return mcp
