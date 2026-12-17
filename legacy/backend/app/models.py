from pydantic import BaseModel, Field


class BookmakerOdds(BaseModel):
    bookmaker: str

    home_odds: float = Field(gt=1)
    draw_odds: float = Field(gt=1)
    away_odds: float = Field(gt=1)

    overround: float

    normalized_home_probability: float
    normalized_draw_probability: float
    normalized_away_probability: float

    total_line: float | None = None
    over_odds: float | None = None
    under_odds: float | None = None
    totals_overround: float | None = None
    normalized_over_probability: float | None = None
    normalized_under_probability: float | None = None


class OutcomeAnalysis(BaseModel):
    outcome: str
    consensus_probability: float
    fair_odds: float
    best_odds: float
    best_bookmaker: str
    edge: float

    is_best_price: bool = True

    anomaly: bool = False
    anomaly_reason: str | None = None


class TotalOutcomeAnalysis(BaseModel):
    outcome: str
    line: float

    consensus_probability: float
    fair_odds: float

    best_odds: float
    best_bookmaker: str

    edge: float

    likely: bool
    assessment: str

    anomaly: bool = False
    anomaly_reason: str | None = None


class FixtureAnalysis(BaseModel):
    fixture_id: str
    league: str
    kickoff: str
    home_team: str
    away_team: str

    bookmaker_count: int
    totals_bookmaker_count: int

    confidence: float
    totals_confidence: float | None = None

    market_expected_goals: float | None = None

    outcomes: list[OutcomeAnalysis]
    totals: list[TotalOutcomeAnalysis]
    bookmakers: list[BookmakerOdds]


class CsvImportResult(BaseModel):
    fixtures_imported: int
    odds_rows_imported: int


class RefreshResult(BaseModel):
    fixtures_imported: int
    odds_rows_imported: int


class Recommendation(BaseModel):
    id: str
    fixture_id: str
    league: str
    kickoff: str
    home_team: str
    away_team: str
    market: str
    selection: str
    bookmaker: str
    bookmaker_id: str
    suggested_stake_eur: float = Field(ge=0)
    reference_bankroll_eur: float = Field(gt=0)
    edge: float
    bookmaker_url: str
    link_type: str
    quote_source: str
    quote_observed_at: str
    fetched_at: str
    expires_at: str


class RecommendationFeed(BaseModel):
    includes_expired: bool = False
    saved_fixtures: int = 0
    checked_at: str
    last_fetched_at: str | None
    fixtures_checked: int
    needs_refresh: bool
    recommendations: list[Recommendation]
    bookmakers: list[dict]
    placement_mode: str = "bookmaker_confirmation"
