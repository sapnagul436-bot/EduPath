from fastapi import FastAPI
from backend.routes.profile import router as profile_router

app = FastAPI(title="EduPath API", version="0.1.0")

app.include_router(profile_router)


@app.get("/api/health")
def health_check():
    return {"status": "ok"}