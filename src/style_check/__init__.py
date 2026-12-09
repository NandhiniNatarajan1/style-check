"""style-check: checks illustrations and scores closeness to an approved style."""


def clamp(value: float, low: float, high: float) -> float:
    """Limit value to the range [low, high]."""
    return max(low, min(value, high))
