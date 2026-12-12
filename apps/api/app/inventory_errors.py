from uuid import uuid4

from fastapi import Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


def install_inventory_errors(app):
    @app.exception_handler(HTTPException)
    async def inventory_error(request: Request, exc: HTTPException):
        if not request.url.path.startswith("/api/v1/"):
            return await http_exception_handler(request, exc)
        code = exc.detail if isinstance(exc.detail, str) and " " not in exc.detail else "request_failed"
        return JSONResponse(
            {"code": code, "message": code.replace("_", " "), "request_id": str(uuid4())},
            status_code=exc.status_code, headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def inventory_validation(request: Request, exc: RequestValidationError):
        if not request.url.path.startswith("/api/v1/"):
            return await request_validation_exception_handler(request, exc)
        return JSONResponse(
            {"code": "invalid_input", "message": "Request validation failed", "request_id": str(uuid4())},
            status_code=422,
        )
