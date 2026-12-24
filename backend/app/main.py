from fastapi import FastAPI
from sqlalchemy import text

from backend.common.response import ApiResponse
from backend.db.session import engine
from backend.exceptions.handler import register_exception_handlers

app = FastAPI()
register_exception_handlers(app)


@app.get("/health/db")
def check_db() -> ApiResponse[dict[str, str]]:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))

    return ApiResponse(data={"database": "connected"})
