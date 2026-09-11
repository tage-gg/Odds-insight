from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .database import initialize_database
from .models import (
    CsvImportResult,
    FixtureAnalysis,
    RefreshResult,
)
from .service import (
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
    yield


app = FastAPI(
    title="Premier League Odds Analyser",
    version="0.2.0",
    lifespan=lifespan,
)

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
