"""Vercel entry point. Converts startup errors into safe, actionable diagnostics."""
import os
from pathlib import Path
from fastapi import FastAPI
app = FastAPI()
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

REQUIRED = {
    "DATABASE_URL": 1,
    "SMART_SESSION_SECRET": 32,
    "SMART_ADMIN_PASSWORD": 12,
    "SMART_MANAGER_PASSWORD": 12,
    "SMART_VIEWER_PASSWORD": 12,
}
CLOUD = bool(os.getenv("VERCEL") or os.getenv("DATABASE_URL"))
BASE = Path(__file__).resolve().parent


def config_issues():
    if not CLOUD:
        return []
    issues = []
    for key, minimum in REQUIRED.items():
        value = os.getenv(key, "")
        if len(value.strip()) < minimum:
            issues.append(key + ": missing or too short")
    url = os.getenv("DATABASE_URL", "")
    if url and not url.startswith(("postgresql://", "postgres://")):
        issues.append("DATABASE_URL: expected PostgreSQL URL, without psql or quotation marks")
    for relative_path in ("index.html", "assets/app.js", "assets/app.css", "assets/ui.css", "DejaVuSans.ttf"):
        if not (BASE / relative_path).is_file():
            issues.append("Missing deployment file: " + relative_path)
    return issues


def safe_error(exc):
    """Never expose credentials, SQL text, file paths, exception messages, or tokens."""
    name = type(exc).__name__
    sqlstate = getattr(exc, "sqlstate", None)
    if name in ("ModuleNotFoundError", "ImportError"):
        return {"stage": "dependencies", "error_type": name,
                "hint": "Check requirements.txt and Vercel Python build logs."}
    if sqlstate == "28P01":
        return {"stage": "database", "error_type": "authentication_failed",
                "hint": "Verify the current Neon connection string and redeploy."}
    if sqlstate == "42501":
        return {"stage": "database", "error_type": "permission_denied",
                "hint": "Use the Neon project owner role."}
    if name in ("OperationalError", "ConnectionTimeout", "ConnectionError"):
        return {"stage": "database", "error_type": name,
                "hint": "Verify Neon connection URL, active database, role and password."}
    if name == "RuntimeError":
        return {"stage": "initialization", "error_type": name,
                "hint": "Check environment variables and runtime files."}
    result = {"stage": "initialization", "error_type": name,
              "hint": "Share this diagnostic JSON, not the environment values."}
    if isinstance(sqlstate, str) and len(sqlstate) == 5 and sqlstate.isalnum():
        result["sqlstate"] = sqlstate
    return result


def unavailable(detail):
    return JSONResponse({"status": "setup_required", "version": "1.2.1", **detail}, status_code=503,
                        headers={"Cache-Control": "no-store"})


def fallback(detail):
    diagnostic = FastAPI(title="SmartSchedule setup")
    @diagnostic.get("/")
    @diagnostic.get("/api/health")
    def setup():
        return unavailable(detail)
    return diagnostic


issues = config_issues()
if issues:
    app = fallback({"stage": "configuration", "issues": issues})
else:
    try:
        from core import *
    except Exception as exc:
        app = fallback(safe_error(exc))
    else:
        if CLOUD:
            @app.middleware("http")
            async def startup_diagnostic(request, call_next):
                try:
                    await run_in_threadpool(initialize)
                except Exception as exc:
                    return unavailable(safe_error(exc))
                return await call_next(request)
