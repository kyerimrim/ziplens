from fastapi import FastAPI
from sqlalchemy import text

from backend.core.exception_handler import register_exception_handlers
from backend.core.response import ApiResponse
from backend.core.session import engine
from backend.document.router import router as document_router
from backend.report.router import router as report_router

app = FastAPI()
register_exception_handlers(app)
app.include_router(document_router)
app.include_router(report_router)


@app.get("/health/db")
def check_db() -> ApiResponse[dict[str, str]]:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))

    return ApiResponse(data={"database": "connected"})
