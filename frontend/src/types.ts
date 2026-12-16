export type Recommendation = {
    id: string;
    fixture_id: string;
    league: string;
    kickoff: string;
    home_team: string;
    away_team: string;
    market: string;
    selection: string;
    bookmaker: string;
    bookmaker_id: string;
    edge: number;
    suggested_stake_eur: number;
    reference_bankroll_eur: number;
    bookmaker_url: string;
    link_type: 'provider_link' | 'homepage';
    quote_source: string;
    quote_observed_at: string;
    fetched_at: string;
    expires_at: string;
};

export type RecommendationFeed = {
    includes_expired: boolean;
    saved_fixtures: number;
    checked_at: string;
    last_fetched_at: string | null;
    fixtures_checked: number;
    needs_refresh: boolean;
    recommendations: Recommendation[];
    placement_mode: 'bookmaker_confirmation';
    bookmakers: { id: string; name: string; url: string; fresh_quotes: number; feed_available: boolean; reference_only?: boolean; status: string }[];
};
