"""Where authentication will plug in. Every API route depends on `current_viewer`.

Local development has no authentication, so every request is the local viewer. Before the API is shared,
replace this function with real verification (for example a signed token from the university's identity
provider). Because every route already depends on it, nothing else needs to change.
"""

from pydantic import BaseModel


class Viewer(BaseModel):
    id: str
    roles: tuple[str, ...]


def current_viewer() -> Viewer:
    return Viewer(id="local-development", roles=("viewer",))
