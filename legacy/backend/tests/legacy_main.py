from contextlib import asynccontextmanager
import os
import secrets

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field

from backend.app.target_quotes import TargetQuote, store_quotes
from fastapi.middleware.cors import CORSMiddleware

from backend.app.database import initialize_database
from backend.app.models import (
    CsvImportResult,
    FixtureAnalysis,
    RefreshResult,
    RecommendationFeed,
)
from backend.app.accounts import router as accounts_router
from backend.app.recommendations import get_recommendations
from backend.tests.legacy_monitor import monitor, router as monitor_router
from backend.app.reddice import router as reddice_router
from backend.app.marathonbet import router as marathonbet_router
from backend.app.norsk_tipping import router as norsk_tipping_router
from backend.app.betinasia import router as betinasia_router
from backend.app.betway import router as betway_router
from backend.app.polymarket import router as polymarket_router
from backend.app.pinnacle import router as pinnacle_router
from backend.app.betfair import router as betfair_router
from backend.app.coolbet import router as coolbet_router
from backend.app.marathonbet_bot import router as marathonbet_bot_router
from backend.app.service import (
    ensure_demo_data,
    get_all_analyses,
    get_analysis,
    import_csv_bytes,
    refresh_real_odds,
    replace_with_demo_data,
)


@asynccontextmanager
async def lifespan(app):
    initialize_database()
    ensure_demo_data()
    try:
        yield
    finally:
        await monitor.stop()


app = FastAPI(
    title="Premier League Odds Analyser",
    version="0.2.0",
    lifespan=lifespan,
)
app.include_router(accounts_router)
app.include_router(monitor_router)
app.include_router(reddice_router)
app.include_router(marathonbet_router)
app.include_router(norsk_tipping_router)
app.include_router(betinasia_router)
app.include_router(coolbet_router)
app.include_router(betway_router)
app.include_router(polymarket_router)
app.include_router(pinnacle_router)
app.include_router(betfair_router)
app.include_router(marathonbet_bot_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/fixtures", response_model=list[FixtureAnalysis])
def fixtures():
    return get_all_analyses()


@app.get("/api/fixtures/{fixture_id}", response_model=FixtureAnalysis)
def fixture(fixture_id):
    result = get_analysis(fixture_id)
    if result is None:
        raise HTTPException(404, "Fixture not found")
    return result


@app.post("/api/refresh-real-odds", response_model=RefreshResult)
async def refresh_real():
    try:
        fixtures_imported, odds_rows_imported = await refresh_real_odds()
    except Exception as e:
        raise HTTPException(400, str(e)) from e

    return RefreshResult(
        fixtures_imported=fixtures_imported,
        odds_rows_imported=odds_rows_imported,
    )


@app.post("/api/import/csv", response_model=CsvImportResult)
async def import_csv(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(400, "Please upload a CSV file")

    try:
        fi, rows = import_csv_bytes(await file.read())
    except (UnicodeDecodeError, ValueError) as e:
        raise HTTPException(400, str(e)) from e

    return CsvImportResult(fixtures_imported=fi, odds_rows_imported=rows)


@app.post("/api/reset-demo")
def reset_demo():
    replace_with_demo_data()
    return {"status": "ok"}


@app.get("/api/recommendations", response_model=RecommendationFeed)
def recommendations(include_expired: bool = False):
    return get_recommendations(include_expired=include_expired)


class QuoteImport(BaseModel):
    quotes: list[TargetQuote] = Field(min_length=1, max_length=500)


@app.post("/api/import/target-quotes")
def import_target_quotes(request: QuoteImport, x_import_token: str = Header(default="")):
    expected = os.getenv("TARGET_QUOTES_IMPORT_TOKEN", "")
    if not expected:
        raise HTTPException(503, "Set TARGET_QUOTES_IMPORT_TOKEN in backend/.env to enable adapters")
    if not secrets.compare_digest(x_import_token, expected):
        raise HTTPException(401, "Invalid adapter token")
    try:
        count = store_quotes(request.quotes)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    return {"imported": count}


@app.post("/api/recommendations/{recommendation_id}/prepare")
def prepare_recommendation(recommendation_id: str):
    # Re-evaluate current stored prices. This endpoint has no placement side effect.
    feed = get_recommendations()
    pick = next((item for item in feed.recommendations if item.id == recommendation_id), None)
    if pick is None:
        raise HTTPException(409, "Selection changed or expired. Refresh the shortlist and review again.")
    return {"recommendation": pick, "checked_at": feed.checked_at,
            "placement_mode": "bookmaker_confirmation", "bet_placed": False}
