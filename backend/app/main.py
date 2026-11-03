
from fastapi import FastAPI
from app.database import Base, engine
from app.models.task import Task
from app.routers.task_router import router as task_router
from fastapi.middleware.cors import CORSMiddleware

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Personal Daily Scheduler")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5500",
        "http://127.0.0.1:5500"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(task_router)


@app.get("/")
def home():
    return {"message": "Personal Daily Scheduler API is running!"}
