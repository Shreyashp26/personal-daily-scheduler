import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from daylight import clock
from daylight.database import init_db
from daylight.routers.task_router import router as task_router
from daylight.routers.note_router import router as note_router
from daylight.routers.calendar_router import router as calendar_router
from daylight.routers.reminder_router import router as reminder_router
from daylight.routers.review_router import router as review_router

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


@app.middleware("http")
async def use_callers_timezone(request: Request, call_next):
    """"Today" means the caller's today: the web app sends its zone in X-Timezone."""
    token = clock.set_request_zone(request.headers.get("x-timezone"))
    try:
        return await call_next(request)
    finally:
        clock.reset_request_zone(token)


app.include_router(task_router)
app.include_router(note_router)
app.include_router(calendar_router)
app.include_router(reminder_router)
app.include_router(review_router)


# Optional single-process mode (used by the Docker image): the API also serves
# the web frontend, so one port is enough. Locally the frontend is usually
# served separately on :5500, so this stays off unless SERVE_FRONTEND is set.
FRONTEND_DIR = Path(
    os.environ.get("FRONTEND_DIR")
    or Path(__file__).resolve().parents[2] / "frontend"
)

# Content-Security-Policy for the single-port mode. The app has no inline
# scripts, so scripts may only come from this server: even if some text were
# ever put into the page unescaped, the browser would refuse to run it.
# Inline *styles* stay allowed (the rendered rows use a few), Google Fonts is
# the only outside host.
CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src https://fonts.gstatic.com",
    "img-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if os.environ.get("SERVE_FRONTEND"):
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Frame-Options"] = "DENY"
    return response


if os.environ.get("SERVE_FRONTEND") and FRONTEND_DIR.is_dir():
    # Mounted last, so every API route above wins over the static files.
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    @app.get("/")
    def home():
        return {"message": "Personal Daily Scheduler API is running!"}
