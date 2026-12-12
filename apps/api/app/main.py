from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from .config import database_url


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
