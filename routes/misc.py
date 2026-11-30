from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from misc import db, models, logging
from sqlalchemy import case, func

from travel import MIN_RIDE_SECONDS

app = APIRouter(tags=["misc"])

@app.get("/stats/users_count")
def get_users_count(session: Session = Depends(db.session_dependency)):
    try:
        count = session.exec(select(func.count()).select_from(models.User)).one()
        return {"users_count": count}
    except Exception:
        raise HTTPException(status_code=500, detail="Error counting users")

LEADERBOARD_HOURS = {
    "total": "hoursTotal",
    "daily": "hoursDaily",
    "weekly": "hoursWeekly",
    "monthly": "hoursMonthly",
}


@app.get("/stats/leaderboard")
def get_leaderboard(types: str = "total", session: Session = Depends(db.session_dependency)):
    sort_key = LEADERBOARD_HOURS.get(types)
    if sort_key is None:
        raise HTTPException(status_code=400, detail="Invalid type")

    user = models.User
    history = models.TravelHistory
    legacy_hours = models.UserHours
    active = models.ActiveTravel
    now = datetime.utcnow()
    starts = {
        "hoursDaily": now.replace(hour=0, minute=0, second=0, microsecond=0),
        "hoursWeekly": now - timedelta(days=7),
        "hoursMonthly": now - timedelta(days=30),
    }
    recorded = (
        select(
            history.user_id,
            func.sum(history.duration).label("hoursTotal"),
            *[
                func.sum(case((history.timestamp >= start, history.duration), else_=0)).label(field)
                for field, start in starts.items()
            ],
        )
        .outerjoin(active, active.travel_id == history.id)
        .where(active.travel_id.is_(None), history.duration >= MIN_RIDE_SECONDS)
        .group_by(history.user_id)
        .subquery()
    )
    fields = tuple(LEADERBOARD_HOURS.values())
    statement = (
        select(user.id, user.username, legacy_hours, *[recorded.c[field] for field in fields])
        .select_from(user)
        .outerjoin(legacy_hours, legacy_hours.user_id == user.id)
        .outerjoin(recorded, recorded.c.user_id == user.id)
        .where(user.is_active.is_(True), legacy_hours.id.is_not(None) | recorded.c.user_id.is_not(None))
        .order_by(legacy_hours.id)
    )
    leaderboard = {}
    for user_id, username, legacy, *seconds in session.exec(statement):
        base = (legacy or legacy_hours(user_id=user_id)).model_dump()
        entry = leaderboard.setdefault(user_id, {**base, "username": username})
        # Old aggregate and GPS records may describe the same trips.
        for field, duration in zip(fields, seconds):
            entry[field] = max(entry[field] or 0, base[field] or 0, (duration or 0) / 3600)

    return {"leaderboard": sorted(leaderboard.values(), key=lambda entry: (-entry[sort_key], entry["user_id"]))}


@app.get("/ping")
def ping():
    return {"message": "pong"}

@app.get("/stats/points_total")
def get_total_points(session: Session = Depends(db.session_dependency)):
    try:
        result = session.exec(select(func.sum(models.User.points))).one()
        total = result or 0
        return {"points_total": total}
    except Exception as e:
        logging.log(f"Error calculating total points: {str(e)}", "error")
        raise HTTPException(status_code=500, detail="Database error")

