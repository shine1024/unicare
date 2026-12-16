from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from .agent_drafts import router as agent_drafts_router
from .advisories import router as advisories_router
from .config import database_url
from .development import router as development_router
from .inventory import router as inventory_router
from .inventory_errors import install_inventory_errors
from .ledger import router as ledger_router
from .operations import router as operations_router
from .releases import router as releases_router
from .risks import router as risks_router
from .snapshots import router as snapshots_router
from .versions import router as versions_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        url = database_url()
    except (ValueError, SQLAlchemyError):
        app.state.engine = None
    else:
        app.state.engine = create_engine(
            url, pool_pre_ping=True, pool_timeout=2,
            connect_args={"connect_timeout": 2, "options": "-c statement_timeout=2000"},
        )
    try:
        yield
    finally:
        if app.state.engine is not None:
            app.state.engine.dispose()


app = FastAPI(title="UniCARE", lifespan=lifespan)
app.include_router(inventory_router)
app.include_router(versions_router)
app.include_router(snapshots_router)
app.include_router(operations_router)
app.include_router(risks_router)
app.include_router(development_router)
app.include_router(releases_router)
app.include_router(ledger_router)
app.include_router(advisories_router)
app.include_router(agent_drafts_router)
install_inventory_errors(app)


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.get("/readyz", responses={503: {"description": "Database unavailable"}})
def readiness(request: Request):
    engine = request.app.state.engine
    if engine is not None:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            pass
        else:
            return {"status": "ready"}
    return JSONResponse({"status": "unavailable"}, status_code=503)
