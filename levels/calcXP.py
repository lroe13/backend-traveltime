import math

from sqlalchemy import update
from sqlmodel import Session

from misc import models


def award_ride(
    user_id: int, minutes: int, session: Session, *, earn_points: bool = False
) -> bool:
    """Update the rider's XP, level, and eligible points in the caller's transaction."""
    statement = (
        update(models.User)
        .where(models.User.id == user_id)
        .values(
            xp=models.User.xp + minutes,
            points=models.User.points + (minutes if earn_points else 0),
        )
        .returning(models.User.xp)
    )
    xp = session.execute(statement).scalar_one_or_none()
    if xp is None:
        return False

    level = calculate_level(xp)
    session.execute(
        update(models.User)
        .where(models.User.id == user_id, models.User.level < level)
        .values(level=level)
    )
    return True


def calculate_level(xp: int) -> int:
    return max(1, int(math.log(xp + 100, 1.5)))
