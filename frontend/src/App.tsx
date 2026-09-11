import { useEffect, useMemo, useState } from 'react';
import {
    getFixtures,
    refreshRealOdds,
    resetDemo,
} from './api';
import type {
    Fixture,
    Outcome,
    TotalOutcome,
} from './types';

const pct = (value: number) =>
    `${(value * 100).toFixed(1)}%`;

const dec = (value: number) =>
    value.toFixed(2);

const outcomeName = (
    fixture: Fixture,
    outcome: Outcome
) => {
    if (outcome.outcome === 'home') {
        return fixture.home_team;
    }

    if (outcome.outcome === 'away') {
        return fixture.away_team;
    }

    return 'Draw';
};

const totalName = (outcome: TotalOutcome) => {
    const direction =
        outcome.outcome === 'over'
            ? 'Over'
            : 'Under';

    return `${direction} ${outcome.line}`;
};

function MatchOutcomeCard({
    fixture,
    outcome,
    minimumEdge,
}: {
    fixture: Fixture;
    outcome: Outcome;
    minimumEdge: number;
}) {
    const qualifies =
        outcome.edge * 100 >= minimumEdge;

    return (
        <section
            className={`outcome ${qualifies ? 'qualifies' : ''
                }`}
        >
            <strong>
                {outcomeName(fixture, outcome)}
            </strong>

            <div className="prob">
                {pct(outcome.consensus_probability)}
            </div>

            <p>
                <span>Fair odds</span>
                <b>{dec(outcome.fair_odds)}</b>
            </p>

            <p>
                <span>Best odds</span>
                <b>{dec(outcome.best_odds)}</b>
            </p>

            <p>
                <span>At</span>
                <b>{outcome.best_bookmaker}</b>
            </p>

            <div
                className={`edge ${outcome.edge > 0
                    ? 'positive'
                    : 'negative'
                    }`}
            >
                {outcome.edge > 0 ? '+' : ''}
                {pct(outcome.edge)} edge
            </div>

            {outcome.anomaly && (
                <div className="warning">
                    ⚠ Possible wrong odds:{' '}
                    {outcome.anomaly_reason}
                </div>
            )}
        </section>
    );
}

function TotalCard({
    outcome,
    minimumEdge,
}: {
    outcome: TotalOutcome;
    minimumEdge: number;
}) {
    const qualifies =
        outcome.edge * 100 >= minimumEdge;

    return (
        <section
            className={`totalOutcome ${qualifies ? 'qualifies' : ''
                }`}
        >
            <div className="totalTop">
                <strong>{totalName(outcome)}</strong>

                <span
                    className={
                        outcome.likely
                            ? 'likelihood likely'
                            : 'likelihood unlikely'
                    }
                >
                    {outcome.likely
                        ? 'More likely'
                        : 'Less likely'}
                </span>
            </div>

            <div className="prob">
                {pct(outcome.consensus_probability)}
            </div>

            <p>
                <span>Fair odds</span>
                <b>{dec(outcome.fair_odds)}</b>
            </p>

            <p>
                <span>Best odds</span>
                <b>{dec(outcome.best_odds)}</b>
            </p>

            <p>
                <span>At</span>
                <b>{outcome.best_bookmaker}</b>
            </p>

            <div
                className={`edge ${outcome.edge > 0
                    ? 'positive'
                    : 'negative'
                    }`}
            >
                {outcome.edge > 0 ? '+' : ''}
                {pct(outcome.edge)} edge
            </div>

            <div
                className={`assessment ${outcome.edge >= 0.03
                    ? 'assessmentGood'
                    : ''
                    }`}
            >
                {outcome.assessment}
            </div>

            {outcome.anomaly && (
                <div className="warning">
                    ⚠ {outcome.anomaly_reason}
                </div>
            )}
        </section>
    );
}

function Card({
    fixture,
    minimumEdge,
}: {
    fixture: Fixture;
    minimumEdge: number;
}) {
    const [open, setOpen] = useState(false);

    const likely = [...fixture.outcomes].sort(
        (a, b) =>
            b.consensus_probability
            - a.consensus_probability
    )[0];

    const matchSelections =
        fixture.outcomes.filter(
            (outcome) =>
                outcome.edge * 100 >= minimumEdge
        ).length;

    const totalSelections =
        fixture.totals.filter(
            (outcome) =>
                outcome.edge * 100 >= minimumEdge
        ).length;

    return (
        <article className="card">
            <div className="head">
                <div>
                    <span className="kick">
                        {fixture.league} ·{' '}
                        {new Date(
                            fixture.kickoff
                        ).toLocaleString([], {
                            weekday: 'short',
                            day: '2-digit',
                            month: 'short',
                            hour: '2-digit',
                            minute: '2-digit',
                        })}
                    </span>

                    <h2>
                        {fixture.home_team}{' '}
                        <i>vs</i>{' '}
                        {fixture.away_team}
                    </h2>
                </div>

                <div className="confidence">
                    <span>Market agreement</span>
                    <b>{pct(fixture.confidence)}</b>
                </div>
            </div>

            <div className="summary">
                <span>Most probable</span>

                <b>
                    {outcomeName(
                        fixture,
                        likely
                    )}{' '}
                    ·{' '}
                    {pct(
                        likely.consensus_probability
                    )}
                </b>

                <small>
                    {fixture.bookmaker_count}{' '}
                    bookmakers
                </small>
            </div>

            <div className="grid">
                {fixture.outcomes.map((outcome) => (
                    <MatchOutcomeCard
                        key={outcome.outcome}
                        fixture={fixture}
                        outcome={outcome}
                        minimumEdge={minimumEdge}
                    />
                ))}
            </div>

            <section className="totalsSection">
                <div className="totalsHeader">
                    <div>
                        <span className="sectionEyebrow">
                            GOALS MARKET
                        </span>

                        <h3>Over / under analysis</h3>
                    </div>

                    {fixture.market_expected_goals !==
                        null && (
                            <div className="expectedGoals">
                                <span>
                                    Market expected goals
                                </span>

                                <b>
                                    {fixture.market_expected_goals.toFixed(
                                        2
                                    )}
                                </b>

                                <small>
                                    Total goals, not team xG
                                </small>
                            </div>
                        )}
                </div>

                {fixture.totals.length > 0 ? (
                    <>
                        <div className="totalsMeta">
                            <span>
                                {
                                    fixture.totals_bookmaker_count
                                }{' '}
                                bookmakers with totals
                            </span>

                            {fixture.totals_confidence !==
                                null && (
                                    <span>
                                        Agreement:{' '}
                                        {pct(
                                            fixture.totals_confidence
                                        )}
                                    </span>
                                )}
                        </div>

                        <div className="totalsGrid">
                            {fixture.totals.map(
                                (outcome) => (
                                    <TotalCard
                                        key={
                                            outcome.outcome
                                        }
                                        outcome={
                                            outcome
                                        }
                                        minimumEdge={
                                            minimumEdge
                                        }
                                    />
                                )
                            )}
                        </div>
                    </>
                ) : (
                    <div className="noTotals">
                        No over/under 2.5 odds were
                        returned for this fixture.
                    </div>
                )}
            </section>

            <div className="footer">
                <span>
                    {matchSelections
                        + totalSelections}{' '}
                    outcomes above filter
                </span>

                <button
                    onClick={() => setOpen(!open)}
                >
                    {open
                        ? 'Hide details'
                        : 'Bookmaker details'}
                </button>
            </div>

            {open && (
                <div className="table">
                    <table>
                        <thead>
                            <tr>
                                <th>Bookmaker</th>
                                <th>Home</th>
                                <th>Draw</th>
                                <th>Away</th>
                                <th>1X2 margin</th>
                                <th>Over 2.5</th>
                                <th>Under 2.5</th>
                                <th>O/U margin</th>
                            </tr>
                        </thead>

                        <tbody>
                            {fixture.bookmakers.map(
                                (row) => (
                                    <tr
                                        key={
                                            row.bookmaker
                                        }
                                    >
                                        <td>
                                            {
                                                row.bookmaker
                                            }
                                        </td>

                                        <td>
                                            {dec(
                                                row.home_odds
                                            )}
                                        </td>

                                        <td>
                                            {dec(
                                                row.draw_odds
                                            )}
                                        </td>

                                        <td>
                                            {dec(
                                                row.away_odds
                                            )}
                                        </td>

                                        <td>
                                            {pct(
                                                row.overround
                                                - 1
                                            )}
                                        </td>

                                        <td>
                                            {row.over_odds !==
                                                null
                                                ? dec(
                                                    row.over_odds
                                                )
                                                : '—'}
                                        </td>

                                        <td>
                                            {row.under_odds !==
                                                null
                                                ? dec(
                                                    row.under_odds
                                                )
                                                : '—'}
                                        </td>

                                        <td>
                                            {row.totals_overround !==
                                                null
                                                ? pct(
                                                    row.totals_overround
                                                    - 1
                                                )
                                                : '—'}
                                        </td>
                                    </tr>
                                )
                            )}
                        </tbody>
                    </table>
                </div>
            )}
        </article>
    );
}

export default function App() {
    const [fixtures, setFixtures] = useState<
        Fixture[]
    >([]);

    const [minimumEdge, setMinimumEdge] =
        useState(0);

    const [status, setStatus] = useState(
        'Connecting…'
    );

    const [busy, setBusy] = useState(false);

    const load = async () => {
        try {
            const data = await getFixtures();

            setFixtures(data);

            setStatus(
                `${data.length} fixtures loaded`
            );
        } catch (error) {
            setStatus(
                error instanceof Error
                    ? error.message
                    : 'Load failed'
            );
        }
    };

    useEffect(() => {
        load();
    }, []);

    const selectionCount = useMemo(() => {
        return fixtures.reduce(
            (total, fixture) => {
                const matchCount =
                    fixture.outcomes.filter(
                        (outcome) =>
                            outcome.edge * 100
                            >= minimumEdge
                    ).length;

                const totalsCount =
                    fixture.totals.filter(
                        (outcome) =>
                            outcome.edge * 100
                            >= minimumEdge
                    ).length;

                return (
                    total
                    + matchCount
                    + totalsCount
                );
            },
            0
        );
    }, [fixtures, minimumEdge]);

    const bookmakerOverview = useMemo(() => {
        const map = new Map<
            string,
            {
                fixtureCount: number;
                totalsCount: number;
            }
        >();

        fixtures.forEach((fixture) => {
            fixture.bookmakers.forEach(
                (bookmaker) => {
                    const previous =
                        map.get(
                            bookmaker.bookmaker
                        ) ?? {
                            fixtureCount: 0,
                            totalsCount: 0,
                        };

                    map.set(
                        bookmaker.bookmaker,
                        {
                            fixtureCount:
                                previous.fixtureCount
                                + 1,

                            totalsCount:
                                previous.totalsCount
                                + (bookmaker.over_odds !==
                                    null
                                    && bookmaker.under_odds !==
                                    null
                                    ? 1
                                    : 0),
                        }
                    );
                }
            );
        });

        return [...map.entries()]
            .map(
                ([
                    bookmaker,
                    {
                        fixtureCount,
                        totalsCount,
                    },
                ]) => ({
                    bookmaker,
                    fixtureCount,
                    totalsCount,
                })
            )
            .sort((a, b) =>
                a.bookmaker.localeCompare(
                    b.bookmaker
                )
            );
    }, [fixtures]);

    const fixturesByKickoff = useMemo(() => {
        return [...fixtures].sort(
            (a, b) =>
                new Date(a.kickoff).getTime()
                - new Date(b.kickoff).getTime()
        );
    }, [fixtures]);

    const reset = async () => {
        setBusy(true);

        try {
            await resetDemo();
            await load();

            setStatus('Demo restored');
        } catch (error) {
            setStatus(
                error instanceof Error
                    ? error.message
                    : 'Reset failed'
            );
        } finally {
            setBusy(false);
        }
    };

    const refresh = async () => {
        setBusy(true);

        try {
            const result =
                await refreshRealOdds();

            await load();

            setStatus(
                `Fetched real odds: ${result.fixtures_imported} fixtures, ${result.odds_rows_imported} bookmaker rows`
            );
        } catch (error) {
            setStatus(
                error instanceof Error
                    ? error.message
                    : 'Real odds refresh failed'
            );
        } finally {
            setBusy(false);
        }
    };

    return (
        <main>
            <header className="hero">
                <div className="eyebrow">
                    PRIVATE · LOCALHOST ·
                    PREMIER LEAGUE
                </div>

                <div className="heroGrid">
                    <div>
                        <h1>
                            Market Consensus
                            <br />
                            Odds Analyser
                        </h1>

                        <p>
                            Analyse de-vigged 1X2
                            and over/under
                            probabilities, market
                            expected goals, fair
                            prices and possible
                            value.
                        </p>
                    </div>

                    <div className="stat">
                        <span>
                            Potential selections
                        </span>

                        <b>
                            {selectionCount}
                        </b>

                        <small>
                            at or above your filter
                        </small>
                    </div>
                </div>
            </header>

            <section className="controls">
                <label className="slider">
                    <span>Minimum edge</span>

                    <input
                        type="range"
                        min="-10"
                        max="20"
                        step="0.5"
                        value={minimumEdge}
                        onChange={(event) =>
                            setMinimumEdge(
                                Number(
                                    event.target
                                        .value
                                )
                            )
                        }
                    />

                    <b>
                        {minimumEdge.toFixed(
                            1
                        )}
                        %
                    </b>
                </label>

                <button
                    className="secondary"
                    onClick={refresh}
                    disabled={busy}
                >
                    Fetch real odds
                </button>

                <button
                    className="secondary"
                    onClick={reset}
                    disabled={busy}
                >
                    Restore demo
                </button>
            </section>

            <details className="bookmakerDropdown">
                <summary>
                    <span>
                        Bookmakers on this page
                    </span>

                    <b>
                        {
                            bookmakerOverview.length
                        }
                    </b>
                </summary>

                {bookmakerOverview.length > 0 ? (
                    <div className="bookmakerList">
                        {bookmakerOverview.map(
                            (item) => (
                                <div
                                    className="bookmakerChip"
                                    key={
                                        item.bookmaker
                                    }
                                >
                                    <strong>
                                        {
                                            item.bookmaker
                                        }
                                    </strong>

                                    <span>
                                        {
                                            item.fixtureCount
                                        }{' '}
                                        fixtures
                                    </span>

                                    <span>
                                        {
                                            item.totalsCount
                                        }{' '}
                                        with O/U
                                    </span>
                                </div>
                            )
                        )}
                    </div>
                ) : (
                    <p className="emptyBookmakers">
                        No bookmakers loaded yet.
                    </p>
                )}
            </details>

            <div className="status">
                {status}
            </div>

            <section className="fixtures">
                {fixturesByKickoff.map(
                    (fixture) => (
                        <Card
                            key={
                                fixture.fixture_id
                            }
                            fixture={
                                fixture
                            }
                            minimumEdge={
                                minimumEdge
                            }
                        />
                    )
                )}
            </section>

            <footer>
                Market estimates are not
                certainty. The expected-goals
                figure is derived from market
                odds and is not a shot-based xG
                model.
            </footer>
        </main>
    );
}