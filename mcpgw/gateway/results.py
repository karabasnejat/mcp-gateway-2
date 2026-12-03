def tool_result(text: str, *, structured: dict | None = None, is_error: bool = False) -> dict:
    """MCP CallToolResult."""
    result: dict = {"content": [{"type": "text", "text": text}], "isError": is_error}
    if structured is not None:
        result["structuredContent"] = structured
    return result
