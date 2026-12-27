"""Same frame continuity rules for the camera, virtual station and file reader."""

from numbers import Integral


def follows(previous, current):
    if (
        isinstance(current, bool)
        or not isinstance(current, Integral)
        or not 0 <= int(current) <= 0xFFFFFFFF
    ):
        return False
    return (
        previous is None
        or int(current) == int(previous) + 1
        or (previous in (65535, 4294967295) and current in (0, 1))
    )
