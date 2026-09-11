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
