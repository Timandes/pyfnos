"""The request contract shared by fnOS business modules and transports."""

from abc import ABC, abstractmethod
from typing import Any


class FnosRequestClient(ABC):
    """Abstract client with a transport-independent business request API."""

    @abstractmethod
    async def request_payload_with_response(
        self, req: str, payload: dict, timeout: float = 10.0
    ) -> Any:
        """Send a CGI request and return its JSON response; timeout is in seconds."""
        raise NotImplementedError
