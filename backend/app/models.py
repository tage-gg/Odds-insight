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


class PaperBankroll(BaseModel):
    starting_bankroll: float
    current_bankroll: float
    open_stakes: float
    available_bankroll: float
    settled_pnl: float


class PaperBet(BaseModel):
    id: int
    fixture_id: str
    league: str
    kickoff: str
    home_team: str
    away_team: str
    market: str
    selection: str
    selection_label: str
    line: float | None = None
    bookmaker: str
    odds: float
    edge: float
    consensus_probability: float
    fair_odds: float
    stake: float
    status: str
    pnl: float
    placed_at: str | None = None
    settled_at: str | None = None
    home_score: int | None = None
    away_score: int | None = None
    result_recorded_at: str | None = None


class PaperPortfolio(BaseModel):
    bankroll: PaperBankroll
    bets: list[PaperBet]


class PaperBotRunRequest(BaseModel):
    starting_bankroll: float = Field(gt=0)
    minimum_edge: float
    stake_fraction: float = Field(gt=0, le=1)
    max_bets: int = Field(gt=0, le=100)
    include_match: bool = True
    include_totals: bool = True
    reset: bool = False


class PaperBotRunResult(BaseModel):
    placed: list[PaperBet]
    considered: int
    skipped_existing: int
    skipped_bankroll: int
    portfolio: PaperPortfolio


class PaperBotResetRequest(BaseModel):
    starting_bankroll: float = Field(gt=0)


class MatchResultSaveRequest(BaseModel):
    fixture_id: str
    home_score: int = Field(ge=0)
    away_score: int = Field(ge=0)


class MatchResultSaveResult(BaseModel):
    settled_count: int
    portfolio: PaperPortfolio
