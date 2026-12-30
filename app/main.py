import logging

from fastapi import Depends, FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .limits import limit
from .routers import access, characters, ministry

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
settings = get_settings()

app = FastAPI(
    title="ChurchOS API",
    description="Ministry operations and biblical education. Software permissions are not spiritual authority.",
    version="1.1.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,  # the browser sends a bearer token, never cookies
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
for module in (ministry, access, characters):
    app.include_router(module.router, prefix="/api/v1", dependencies=[Depends(limit("api", 240, 60, by_account=True))])


@app.get("/health/live", tags=["Health"])
def live():
    return {"status": "alive"}


@app.get("/health/ready", tags=["Health"])
def ready(response: Response, db: Session = Depends(get_db)):
    checks = {"signIn": "configured" if settings.firebase_configured else "not configured"}
    try:
        db.execute(text("SELECT 1 FROM users LIMIT 1"))
        checks["database"] = "ok"
    except SQLAlchemyError as exc:
        logger.error("Database check failed: %s", type(exc).__name__)
        checks["database"] = "unavailable"
    ok = checks["database"] == "ok" and settings.firebase_configured
    response.status_code = 200 if ok else 503
    return {"status": "ready" if ok else "not ready", "checks": checks}
