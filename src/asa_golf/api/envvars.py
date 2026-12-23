"""Reading settings from the environment. A malformed value raises ValueError naming the variable, never its value
(which may be a secret), so a misconfigured API does not start."""

from collections.abc import Mapping

TRUE = frozenset({"true", "1", "yes", "on", "enabled"})
FALSE = frozenset({"false", "0", "no", "off", "disabled"})


def read_text(env: Mapping[str, str], name: str, default: str = "") -> str:
    return env.get(name, default).strip()


def read_flag(env: Mapping[str, str], name: str, default: bool) -> bool:
    value = read_text(env, name).lower()
    if not value:
        return default
    if value in TRUE:
        return True
    if value in FALSE:
        return False
    raise ValueError(f"{name} must be true or false (or enabled or disabled)")


def read_int(env: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    value = read_text(env, name)
    if not value:
        return default
    try:
        number = int(value)
    except ValueError:
        raise ValueError(f"{name} must be a whole number") from None
    if not low <= number <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return number


def read_float(env: Mapping[str, str], name: str, default: float, low: float, high: float) -> float:
    value = read_text(env, name)
    if not value:
        return default
    try:
        number = float(value)
    except ValueError:
        raise ValueError(f"{name} must be a number") from None
    if not low <= number <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return number


def read_list(env: Mapping[str, str], name: str) -> tuple[str, ...]:
    """A comma-separated list, without blanks."""
    return tuple(part.strip() for part in read_text(env, name).split(",") if part.strip())
