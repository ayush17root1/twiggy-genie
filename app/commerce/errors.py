"""Stable coded error raised by commerce and auth services."""


class CommerceError(Exception):
    """Domain error mapped cleanly to HTTP responses and MCP ToolError."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.status_code = status_code

    def to_detail(self) -> str:
        return f"{self.code}: {self.message}"
