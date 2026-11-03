"""Anonymous visitor identity for view counting: a salted hash, never the raw address."""

import hashlib
import hmac


class VisitorHasher:
    """HMAC-SHA256(salt, ip + user-agent) as 64 hex characters.

    The backend only ever sees this hash (POST /api/v1/articles/{slug}/views), so it can count one
    view per visitor without storing who the visitor is. Rotating the salt forgets every visitor.
    """

    def __init__(self, salt: bytes) -> None:
        if not salt:
            raise ValueError("salt must not be empty")
        self._salt = salt

    def hash(self, ip: str, user_agent: str) -> str:
        message = f"{ip}\n{user_agent}".encode()
        return hmac.new(self._salt, message, hashlib.sha256).hexdigest()
