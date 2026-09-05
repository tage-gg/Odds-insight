export type Outcome = {
    outcome: 'home' | 'draw' | 'away';
    consensus_probability: number;
    fair_odds: number;
    best_odds: number;
    best_bookmaker: string;
    edge: number;
    is_best_price: boolean;
    anomaly: boolean;
    anomaly_reason: string | null;
};

export type TotalOutcome = {
    outcome: 'over' | 'under';
    line: number;
    consensus_probability: number;
    fair_odds: number;
    best_odds: number;
    best_bookmaker: string;
    edge: number;
    likely: boolean;
    assessment: string;
    anomaly: boolean;
    anomaly_reason: string | null;
};

export type BookmakerOdds = {
    bookmaker: string;

    home_odds: number;
    draw_odds: number;
    away_odds: number;

    overround: number;

    normalized_home_probability: number;
    normalized_draw_probability: number;
    normalized_away_probability: number;

    total_line: number | null;
    over_odds: number | null;
    under_odds: number | null;
    totals_overround: number | null;
    normalized_over_probability: number | null;
    normalized_under_probability: number | null;
};

export type Fixture = {
    fixture_id: string;
    league: string;
    kickoff: string;
    home_team: string;
    away_team: string;

    bookmaker_count: number;
    totals_bookmaker_count: number;

    confidence: number;
    totals_confidence: number | null;

    market_expected_goals: number | null;

    outcomes: Outcome[];
    totals: TotalOutcome[];
    bookmakers: BookmakerOdds[];
};

export type PaperBankroll = {
    starting_bankroll: number;
    current_bankroll: number;
    open_stakes: number;
    available_bankroll: number;
    settled_pnl: number;
};

export type PaperBet = {
    id: number;
    fixture_id: string;
    league: string;
    kickoff: string;
    home_team: string;
    away_team: string;
    market: 'match' | 'total';
    selection: string;
    selection_label: string;
    line: number | null;
    bookmaker: string;
    odds: number;
    edge: number;
    consensus_probability: number;
    fair_odds: number;
    stake: number;
    status: string;
    pnl: number;
    placed_at: string | null;
    settled_at: string | null;
    home_score: number | null;
    away_score: number | null;
    result_recorded_at: string | null;
};

export type PaperPortfolio = {
    bankroll: PaperBankroll;
    bets: PaperBet[];
};

export type PaperBotRunRequest = {
    starting_bankroll: number;
    minimum_edge: number;
    stake_fraction: number;
    max_bets: number;
    include_match: boolean;
    include_totals: boolean;
    reset: boolean;
};

export type PaperBotRunResult = {
    placed: PaperBet[];
    considered: number;
    skipped_existing: number;
    skipped_bankroll: number;
    portfolio: PaperPortfolio;
};

export type MatchResultSaveResult = {
    settled_count: number;
    portfolio: PaperPortfolio;
};
