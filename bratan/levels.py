"""Levels for the shared pet."""

LEVELS = [
    (0, "малёк"),
    (80, "которыба"),
    (250, "братан"),
    (600, "которыба-братан"),
    (1200, "гой в квадрате"),
    (2200, "легенда дна"),
    (4000, "фовр.ноль"),
]


def level_info(xp: int):
    """Return (level, title, next_xp, progress 0..1)."""
    level = 1
    title = LEVELS[0][1]
    for index, (need, name) in enumerate(LEVELS, start=1):
        if xp >= need:
            level = index
            title = name
        else:
            break
    if level < len(LEVELS):
        next_xp = LEVELS[level][0]
        prev_xp = LEVELS[level - 1][0]
        progress = (xp - prev_xp) / max(1, next_xp - prev_xp)
    else:
        next_xp = None
        progress = 1.0
    return level, title, next_xp, max(0.0, min(1.0, progress))
