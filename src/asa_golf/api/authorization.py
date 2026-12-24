"""Authorization: what a viewer may do. Deny by default.

Every route has exactly one access rule in ROUTE_RULES. A request to a route without a rule is refused, and a test checks
that every route has one. Roles grant permissions (ROLE_PERMISSIONS); a rule names the permission a route needs. The
matrix is documented in docs/security.md, and a test checks that the document and this module agree.

- Roles come only from verified token claims (`asa_golf.api.security`). Nothing else a client sends can add a role.
- Open registration (PM decision, Sprint 8): with ASA_GOLF_OIDC_DEFAULT_ROLE=member, every signed-in account is a
  `member`, which reads all approved golf data as coaches and analysts do. Administrative routes need `admin`, which
  only Clerk's dashboard or backend can set (public metadata), or which the project manager may give everyone for a
  time with ASA_GOLF_OIDC_DEFAULT_ROLE=member,admin. A user cannot change her own roles.
- Athletes: refused until the project manager approves athlete access (ASA_GOLF_ATHLETE_ACCESS). When enabled, an
  athlete may read only `own_player` routes, and only for the player id in her verified token. With the default
  `member` role, an athlete's account also reads what every member reads.
- A query parameter that selects one player's individual data (`player_id`) needs the player permission even on a
  team route, so a parameter cannot widen access.
- Other schools' players are never stored, so no rule can expose them. Held identities are never players.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from fastapi import Depends, Request, Response
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials

from .ratelimit import RateLimiter
from .security import AuthError, Viewer, bearer


class Permission(StrEnum):
    READ_TEAM = "read:team"  # team-level results and analytics, the catalog
    READ_PLAYERS = "read:players"  # every UC Davis player's individual data
    READ_OWN_PLAYER = "read:own_player"  # an athlete's own individual data
    READ_OPERATIONS = "read:operations"  # API health and the dataset's load status
    ADMIN = "admin"  # administrative routes


_READER = frozenset({Permission.READ_TEAM, Permission.READ_PLAYERS, Permission.READ_OPERATIONS})
ROLE_PERMISSIONS: Mapping[str, frozenset[Permission]] = {
    "admin": frozenset({Permission.READ_OPERATIONS, Permission.ADMIN}),
    "coach": _READER,
    "analyst": _READER,
    "member": _READER,  # the standard registered user
    "athlete": frozenset({Permission.READ_OWN_PLAYER}),
}

Policy = Literal["public", "authenticated", "team", "players", "own_player", "operations", "admin"]
RouteRateClass = Literal["unauthenticated", "read", "expensive", "admin"]
POLICY_PERMISSION: Mapping[str, Permission] = {
    "team": Permission.READ_TEAM, "players": Permission.READ_PLAYERS, "operations": Permission.READ_OPERATIONS,
    "admin": Permission.ADMIN,
}


@dataclass(frozen=True)
class AccessRule:
    policy: Policy
    rate_class: RouteRateClass
    player_params: tuple[str, ...] = ()  # query parameters that select one player's individual data


_ONE_PLAYER = ("player_id",)
PREFIX = "/api/v1"
ROUTE_RULES: Mapping[str, AccessRule] = {PREFIX + path: rule for path, rule in {
    "/livez": AccessRule("public", "unauthenticated"),
    "/readyz": AccessRule("public", "unauthenticated"),
    "/me": AccessRule("authenticated", "read"),
    "/health": AccessRule("operations", "read"),
    "/dataset": AccessRule("operations", "read"),
    "/seasons": AccessRule("team", "read"),
    "/tournaments": AccessRule("team", "read"),
    "/players": AccessRule("players", "expensive"),
    "/players/{player_id}/summary": AccessRule("own_player", "expensive"),
    "/players/{player_id}/trends": AccessRule("own_player", "expensive"),
    "/players/{player_id}/scoring": AccessRule("own_player", "read"),
    "/team/results": AccessRule("team", "read"),
    "/team/timeline": AccessRule("team", "expensive"),
    "/team/scoring": AccessRule("team", "expensive"),
    "/team/segments": AccessRule("team", "expensive", _ONE_PLAYER),
    "/tournaments/{tournament_id}/team-results": AccessRule("team", "read"),
    "/tournaments/{tournament_id}/segments": AccessRule("team", "expensive", _ONE_PLAYER),
    "/tournaments/{tournament_id}/holes": AccessRule("team", "expensive", _ONE_PLAYER),
    "/tournaments/{tournament_id}/scorecards": AccessRule("players", "read"),
    "/courses/{course_id}/holes": AccessRule("team", "expensive", _ONE_PLAYER),
    "/historical/events": AccessRule("team", "read"),
    "/historical/events/{event_id}": AccessRule("players", "read"),
    "/historical/players": AccessRule("players", "expensive"),
    "/historical/players/{player_id}": AccessRule("own_player", "read"),
    "/admin/runtime": AccessRule("admin", "admin"),
}.items()}

PLAYER_ID = re.compile(r"[1-9][0-9]{0,9}")


def permissions_for(viewer: Viewer, athlete_access: bool) -> frozenset[Permission]:
    """The union of the viewer's roles' permissions. The athlete role counts only when athlete access is enabled and
    the token names her player record."""
    granted: set[Permission] = set()
    for role in viewer.roles:
        if role == "athlete" and not (athlete_access and viewer.player_id is not None):
            continue
        granted |= ROLE_PERMISSIONS.get(role, frozenset())
    return frozenset(granted)


def _is_own_player(viewer: Viewer, path_params: Mapping[str, str]) -> bool:
    raw = str(path_params.get("player_id", ""))
    return viewer.player_id is not None and PLAYER_ID.fullmatch(raw) is not None and int(raw) == viewer.player_id


def authorize(viewer: Viewer, rule: AccessRule, path_params: Mapping[str, str], query_names: Iterable[str],
              athlete_access: bool) -> None:
    """Raise 403 unless the viewer may use this route with these parameters."""
    if rule.policy in ("public", "authenticated"):
        return
    granted = permissions_for(viewer, athlete_access)
    if not granted:
        if "athlete" in viewer.roles and not athlete_access:
            raise AuthError(403, "forbidden", "athlete access to the API is not enabled yet")
        if "athlete" in viewer.roles:
            raise AuthError(403, "forbidden", "this athlete account is not linked to a player record")
        raise AuthError(403, "forbidden", "this account has no role that may read the API")
    if rule.policy == "own_player":
        allowed = Permission.READ_PLAYERS in granted or (
            Permission.READ_OWN_PLAYER in granted and _is_own_player(viewer, path_params))
    else:
        allowed = POLICY_PERMISSION[rule.policy] in granted
    if allowed and set(rule.player_params) & set(query_names):
        allowed = Permission.READ_PLAYERS in granted
    if not allowed:
        raise AuthError(403, "forbidden", "this account may not access this resource")


def rule_for(request: Request) -> AccessRule | None:
    route = request.scope.get("route")
    return ROUTE_RULES.get(route.path) if isinstance(route, APIRoute) else None


def _authenticate(request: Request, credentials: HTTPAuthorizationCredentials | None, limiter: RateLimiter,
                  client: str) -> Viewer:
    authenticator = request.app.state.authenticator
    if authenticator.mode == "local":
        return authenticator.authenticate(credentials)
    if credentials is None or not credentials.credentials:
        limiter.enforce("unauthenticated", client)
        return authenticator.authenticate(credentials)  # raises 401 not_authenticated
    limiter.ensure_available("auth_failure", client)  # an address that keeps sending bad tokens waits
    try:
        return authenticator.authenticate(credentials)
    except AuthError as exc:
        if exc.status_code == 401:
            limiter.record("auth_failure", client)
        raise


def access_control(request: Request, response: Response,
                   credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    """Applied to every route: find the route's rule (deny without one), authenticate, rate-limit, authorize."""
    rule = rule_for(request)
    if rule is None:
        raise AuthError(403, "forbidden", "no access rule is defined for this resource")
    limiter: RateLimiter = request.app.state.rate_limiter
    client = f"ip:{getattr(request.state, 'client_ip', 'unknown')}"
    if rule.policy == "public":
        limiter.enforce("unauthenticated", client, response)
        return
    viewer = _authenticate(request, credentials, limiter, client)
    request.state.viewer = viewer
    limiter.enforce(rule.rate_class, f"user:{viewer.id}", response)
    authorize(viewer, rule, request.path_params, request.query_params.keys(),
              request.app.state.settings.athlete_access)
