"""
PayGuard Backend – Application Entry Point
============================================
FastAPI application factory with middleware, CORS, rate limiting,
exception handlers, and router registration.

Run with:
    uvicorn src.main:app --reload --port 8000
"""

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.core.config import get_settings, validate_production_settings
from src.core.database import init_db
from src.core.security import limiter

settings = get_settings()
is_production = settings.ENVIRONMENT.lower() == "production"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan handler.
    Runs at startup and shutdown.
    """
    # ── Startup ──────────────────────────────────────────────────
    validate_production_settings(settings)

    print("=" * 60)
    print(f"  [PayGuard] {settings.APP_NAME} v{settings.APP_VERSION}")
    print(f"  Environment: {settings.ENVIRONMENT}")
    print("=" * 60)

    # Initialize database tables
    await init_db()
    print("  > Database initialized")

    # Pre-load ML models
    try:
        from src.transactions.service import TransactionService
        predictor = TransactionService._get_predictor()
        if predictor is not None:
            print("  > ML models loaded successfully")
        elif is_production:
            print("  [ERROR] ML models NOT loaded - production /predict will fail closed (503)!")
        else:
            print("  [WARN] ML models NOT loaded - predictions will use demo fallback!")
    except Exception as e:
        print(f"  [WARN] ML models not available: {e}")

    print("  > Application ready")
    print("=" * 60)

    yield

    # ── Shutdown ─────────────────────────────────────────────────
    print("  Shutting down PayGuard...")


# ── Application Factory ──────────────────────────────────────────

app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "AI-Powered Real-Time UPI Fraud Detection System. "
        "Hybrid ML pipeline using Isolation Forest + XGBoost "
        "with SHAP explainability."
    ),
    version=settings.APP_VERSION,
    lifespan=lifespan,
    docs_url=None if is_production else "/docs",
    redoc_url=None if is_production else "/redoc",
    openapi_url=None if is_production else "/openapi.json",
)


ALLOWED_ORIGINS = list(
    dict.fromkeys([*settings.CORS_ORIGINS, "https://payguard-app-six.vercel.app"])
)


def _cors_response(request: Request, response: JSONResponse) -> JSONResponse:
    """Attach CORS headers only when Origin is explicitly allowed."""
    origin = request.headers.get("origin")
    if origin and origin in ALLOWED_ORIGINS:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "*"
        response.headers["Vary"] = "Origin"
    return response


# Attach SlowAPI limiter to the app with CORS-aware 429 handler
app.state.limiter = limiter


@app.exception_handler(RateLimitExceeded)
async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded):
    """Return a CORS-safe 429 response when rate limits are exceeded."""
    return _cors_response(
        request,
        JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": f"Rate limit exceeded: {exc.detail}"},
        ),
    )


app.add_middleware(SlowAPIMiddleware)

# ── CORS Middleware ──────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Security Headers Middleware ──────────────────────────────────

_DOCS_PATHS = {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Add standard security headers (Helmet equivalent)."""
    response = await call_next(request)
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if is_production or request.url.path not in _DOCS_PATHS:
        response.headers["Content-Security-Policy"] = "default-src 'self'"
    return response


# ── Request Timing Middleware ────────────────────────────────────

@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    """Add X-Process-Time header to all responses."""
    start_time = time.perf_counter()
    response = await call_next(request)
    process_time = time.perf_counter() - start_time
    response.headers["X-Process-Time"] = f"{process_time:.4f}"
    return response


# ── Global Exception Handlers ───────────────────────────────────

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Handle standard HTTP exceptions."""
    return _cors_response(
        request,
        JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
        ),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Handle validation exceptions."""
    return _cors_response(
        request,
        JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": exc.errors()},
        ),
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catch-all exception handler for unhandled errors. Sanitized for production."""
    print(f"INTERNAL_SERVER_ERROR: {type(exc).__name__}: {str(exc)}")
    return _cors_response(
        request,
        JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal error occurred. Please try again later."},
        ),
    )


# ── Register Routers ────────────────────────────────────────────

from src.auth.router import router as auth_router
from src.users.router import router as users_router
from src.transactions.router import router as transactions_router
from src.admin.router import router as admin_router

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(transactions_router)
app.include_router(admin_router)


# ── Health Check ─────────────────────────────────────────────────

@app.get("/", tags=["Health"])
async def root():
    """Health check endpoint (no internal environment details exposed)."""
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "operational",
    }


@app.get("/health", tags=["Health"])
async def health_check():
    """Detailed health check."""
    from src.transactions.service import TransactionService
    models_loaded = TransactionService._predictor is not None
    return {
        "status": "healthy" if models_loaded else "degraded",
        "database": "connected",
        "ml_models": "loaded" if models_loaded else "not_loaded",
        "version": settings.APP_VERSION,
    }
