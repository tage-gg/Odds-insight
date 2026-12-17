"""Shared quote format for all direct providers."""
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class MarketQuote(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    id: str
    event_id: str
    league: str
    home_team: str
    away_team: str
    kickoff: AwareDatetime
    market: str
    selection: str
    decimal_odds: float = Field(gt=1, le=1000)
    observed_at: AwareDatetime
    source_url: str
    event_url: str | None = None
