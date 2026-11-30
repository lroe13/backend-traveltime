from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from misc import db
from routes import account, admin, auth, gamling, levels, misc, travel


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_database()
    yield


app = FastAPI(
    title="TravelTime API",
    version="0.0.3",
    description="Track public transit trips and view your travel activity.",
    lifespan=lifespan,
)

allowed_origins = os.getenv("CORS_ALLOWED_ORIGINS", "*")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in allowed_origins.split(",") if origin.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (auth.app, account.app, travel.app, misc.app, gamling.app, levels.app, admin.app):
    app.include_router(router)
