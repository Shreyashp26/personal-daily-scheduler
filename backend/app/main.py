from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import init_db
from app.routers.task_router import router as task_router
from app.routers.note_router import router as note_router
from app.routers.calendar_router import router as calendar_router
from app.routers.reminder_router import router as reminder_router

init_db()

app = FastAPI(title="Personal Daily Scheduler")

app.add_middleware(
    CORSMiddleware,
    # Local development: any localhost port may call the API, so the
    # frontend can be served on 5500, 5501, ... without touching this file.
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(task_router)
app.include_router(note_router)
app.include_router(calendar_router)
app.include_router(reminder_router)


@app.get("/")
def home():
    return {"message": "Personal Daily Scheduler API is running!"}
