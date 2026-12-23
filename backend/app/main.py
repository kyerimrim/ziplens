from fastapi import FastAPI

from sqlalchemy import text

from backend.db.session import engine

app = FastAPI()

@app.get("/health/db")
def check_db():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))

    return {"database": "connected"}


@app.get("/")
def read_root():
    return {"Hello": "World"}


@app.get("/items/{item_id}")
def read_item(item_id: int, q: str | None = None):
    return {"item_id": item_id, "q": q}
