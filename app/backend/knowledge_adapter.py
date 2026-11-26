"""Connect the MCP tool to a configured company knowledge retriever."""

from importlib import import_module


CHUNK_FIELDS = ("document_id", "chunk_id", "text", "source")


def _error(code: str, message: str, *, retryable: bool = False) -> dict:
    return {"error": {"code": code, "message": message, "retryable": retryable}}


def search_knowledge(arguments: dict, retriever_path: str | None) -> dict:
    """Validate the request and adapt retrieval results to the shared contract."""
    if arguments.keys() != {"query", "limit"}:
        return _error("invalid_arguments", "Provide query and limit as the only tool arguments.")

    query, limit = arguments["query"], arguments["limit"]
    if not isinstance(query, str) or not query.strip():
        return _error("invalid_query", "Provide a nonempty query string.")
    if type(limit) is not int or limit < 1:
        return _error("invalid_limit", "Provide a positive integer limit.")

    if not retriever_path:
        return _error("retrieval_unavailable", "The knowledge retriever is not configured.")

    try:
        module_name, function_name = retriever_path.split(":", 1)
        retrieve = getattr(import_module(module_name), function_name)
        if not callable(retrieve):
            raise TypeError("Expected a retrieval callable.")
    except Exception:
        return _error("retrieval_unavailable", "The configured knowledge retriever could not be loaded.")

    try:
        chunks = retrieve(query=query.strip(), limit=limit)
    except (ConnectionError, TimeoutError):
        return _error("retrieval_unavailable", "The knowledge service is temporarily unavailable.", retryable=True)
    except Exception:
        return _error("retrieval_unavailable", "The knowledge retriever failed.")

    if not isinstance(chunks, list):
        return _error("invalid_retrieval_result", "The knowledge retriever must return a list of passages.")

    results = []
    for chunk in chunks[:limit]:
        if not isinstance(chunk, dict) or any(
            not isinstance(chunk.get(field), str) or not chunk[field].strip()
            for field in CHUNK_FIELDS
        ):
            return _error("invalid_retrieval_result", "Each passage must include text and a source reference.")
        results.append({field: chunk[field] for field in CHUNK_FIELDS})

    return {"chunks": results}
