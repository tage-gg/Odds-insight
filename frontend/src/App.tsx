import { useEffect, useMemo, useState } from 'react';
import {
    getPaperPortfolio,
    getFixtures,
    refreshRealOdds,
    resetPaperBot,
    resetDemo,
    runPaperBot,
    saveMatchResult,
    uploadCsv,
} from './api';
import type {
    Fixture,
    Outcome,
    PaperBet,
    PaperPortfolio,
    TotalOutcome,
} from './types';

const pct = (value: number) =>
    `${(value * 100).toFixed(1)}%`;

const dec = (value: number) =>
    value.toFixed(2);

const money = (value: number) =>
    new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency: 'USD',
    }).format(value);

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

function PaperBotPanel({
    portfolio,
    fixtures,
    startingBankroll,
    minimumEdge,
    stakePercent,
    maxBets,
    includeMatch,
    includeTotals,
    busy,
    status,
    onStartingBankrollChange,
    onMinimumEdgeChange,
    onStakePercentChange,
    onMaxBetsChange,
    onIncludeMatchChange,
    onIncludeTotalsChange,
    onRun,
    onReset,
    onSaveResult,
}: {
    portfolio: PaperPortfolio | null;
    fixtures: Fixture[];
    startingBankroll: number;
    minimumEdge: number;
    stakePercent: number;
    maxBets: number;
    includeMatch: boolean;
    includeTotals: boolean;
    busy: boolean;
    status: string;
    onStartingBankrollChange: (value: number) => void;
    onMinimumEdgeChange: (value: number) => void;
    onStakePercentChange: (value: number) => void;
    onMaxBetsChange: (value: number) => void;
    onIncludeMatchChange: (value: boolean) => void;
    onIncludeTotalsChange: (value: boolean) => void;
    onRun: (reset: boolean) => void;
    onReset: () => void;
    onSaveResult: (
        fixtureId: string,
        homeScore: number,
        awayScore: number
    ) => void;
}) {
    const [scores, setScores] = useState<
        Record<
            string,
            {
                home: string;
                away: string;
            }
        >
    >({});

    const bankroll =
        portfolio?.bankroll ?? {
            starting_bankroll: 0,
            current_bankroll: 0,
            open_stakes: 0,
            available_bankroll: 0,
            settled_pnl: 0,
        };

    const openBets =
        portfolio?.bets.filter(
            (bet) => bet.status === 'open'
        ) ?? [];

    const openFixtures = openBets.reduce<
        Record<string, PaperBet>
    >((map, bet) => {
        map[bet.fixture_id] = bet;
        return map;
    }, {});

    /*
     * Convert the open fixture map into an array and sort
     * the matches by their actual kickoff date.
     *
     * We use the fixture list because Fixture already contains
     * the kickoff timestamp.
     */
    const sortedOpenFixtures = Object.values(
        openFixtures
    ).sort((a, b) => {
        const fixtureA = fixtures.find(
            (fixture) =>
                fixture.fixture_id === a.fixture_id
        );

        const fixtureB = fixtures.find(
            (fixture) =>
                fixture.fixture_id === b.fixture_id
        );

        const timeA = fixtureA
            ? new Date(fixtureA.kickoff).getTime()
            : Number.MAX_SAFE_INTEGER;

        const timeB = fixtureB
            ? new Date(fixtureB.kickoff).getTime()
            : Number.MAX_SAFE_INTEGER;

        return timeA - timeB;
    });

    const allBets = portfolio?.bets ?? [];

    return (
        <section className="paperBot">
            <div className="paperHeader">
                <div>
                    <span className="sectionEyebrow">
                        PAPER BOT
                    </span>

                    <h2>Saved paper betting</h2>
                </div>

                <div className="paperStats">
                    <div>
                        <span>Available</span>
                        <b>
                            {money(
                                bankroll.available_bankroll
                            )}
                        </b>
                    </div>

                    <div>
                        <span>Open stakes</span>
                        <b>
                            {money(
                                bankroll.open_stakes
                            )}
                        </b>
                    </div>

                    <div>
                        <span>Open bets</span>
                        <b>{openBets.length}</b>
                    </div>
                </div>
            </div>

            <div className="paperControls">
                <label>
                    <span>Starting bankroll</span>
                    <input
                        type="number"
                        min="1"
                        value={startingBankroll}
                        onChange={(event) =>
                            onStartingBankrollChange(
                                Number(
                                    event.target.value
                                )
                            )
                        }
                    />
                </label>

                <label>
                    <span>Bot edge</span>
                    <input
                        type="number"
                        step="0.5"
                        value={minimumEdge}
                        onChange={(event) =>
                            onMinimumEdgeChange(
                                Number(
                                    event.target.value
                                )
                            )
                        }
                    />
                </label>

                <label>
                    <span>Max stake %</span>
                    <input
                        type="number"
                        min="0.1"
                        max="100"
                        step="0.1"
                        value={stakePercent}
                        onChange={(event) =>
                            onStakePercentChange(
                                Number(
                                    event.target.value
                                )
                            )
                        }
                    />
                </label>

                <label>
                    <span>Max bets</span>
                    <input
                        type="number"
                        min="1"
                        max="100"
                        value={maxBets}
                        onChange={(event) =>
                            onMaxBetsChange(
                                Number(
                                    event.target.value
                                )
                            )
                        }
                    />
                </label>

                <div className="marketToggles">
                    <label>
                        <input
                            type="checkbox"
                            checked={includeMatch}
                            onChange={(event) =>
                                onIncludeMatchChange(
                                    event.target.checked
                                )
                            }
                        />
                        <span>1X2</span>
                    </label>

                    <label>
                        <input
                            type="checkbox"
                            checked={includeTotals}
                            onChange={(event) =>
                                onIncludeTotalsChange(
                                    event.target.checked
                                )
                            }
                        />
                        <span>O/U</span>
                    </label>
                </div>

                <button
                    className="secondary"
                    onClick={() => onRun(false)}
                    disabled={busy}
                >
                    Run bot
                </button>

                <button
                    className="secondary"
                    onClick={() => onRun(true)}
                    disabled={busy}
                >
                    Reset and run
                </button>

                <button
                    className="secondary"
                    onClick={onReset}
                    disabled={busy}
                >
                    Clear paper data
                </button>
            </div>

            <div className="paperStatus">
                {status}
            </div>

            <div className="resultGrid">
                {sortedOpenFixtures.map(
                    (fixture) => {
                        const score =
                            scores[
                            fixture.fixture_id
                            ] ?? {
                                home: '',
                                away: '',
                            };

                        const homeScore =
                            Number(score.home);

                        const awayScore =
                            Number(score.away);

                        const canSave =
                            score.home !== ''
                            && score.away !== ''
                            && homeScore >= 0
                            && awayScore >= 0;

                        const fixtureDetails =
                            fixtures.find(
                                (item) =>
                                    item.fixture_id ===
                                    fixture.fixture_id
                            );

                        return (
                            <div
                                className="resultCard"
                                key={
                                    fixture.fixture_id
                                }
                            >
                                {fixtureDetails && (
                                    <span
                                        style={{
                                            display:
                                                'block',
                                            marginBottom:
                                                '6px',
                                            color:
                                                '#66e3ba',
                                            fontSize:
                                                '12px',
                                            fontWeight:
                                                800,
                                            textTransform:
                                                'uppercase',
                                            letterSpacing:
                                                '0.08em',
                                        }}
                                    >
                                        {new Date(
                                            fixtureDetails.kickoff
                                        ).toLocaleString(
                                            [],
                                            {
                                                weekday:
                                                    'short',
                                                day: '2-digit',
                                                month: 'short',
                                                hour: '2-digit',
                                                minute:
                                                    '2-digit',
                                            }
                                        )}
                                    </span>
                                )}

                                <strong>
                                    {
                                        fixture.home_team
                                    }{' '}
                                    vs{' '}
                                    {
                                        fixture.away_team
                                    }
                                </strong>

                                <div className="scoreInputs">
                                    <label>
                                        <span>
                                            {
                                                fixture.home_team
                                            }
                                        </span>

                                        <input
                                            type="number"
                                            min="0"
                                            value={
                                                score.home
                                            }
                                            onChange={(
                                                event
                                            ) =>
                                                setScores(
                                                    {
                                                        ...scores,
                                                        [fixture.fixture_id]:
                                                        {
                                                            ...score,
                                                            home: event
                                                                .target
                                                                .value,
                                                        },
                                                    }
                                                )
                                            }
                                        />
                                    </label>

                                    <label>
                                        <span>
                                            {
                                                fixture.away_team
                                            }
                                        </span>

                                        <input
                                            type="number"
                                            min="0"
                                            value={
                                                score.away
                                            }
                                            onChange={(
                                                event
                                            ) =>
                                                setScores(
                                                    {
                                                        ...scores,
                                                        [fixture.fixture_id]:
                                                        {
                                                            ...score,
                                                            away: event
                                                                .target
                                                                .value,
                                                        },
                                                    }
                                                )
                                            }
                                        />
                                    </label>

                                    <button
                                        className="secondary"
                                        onClick={() =>
                                            onSaveResult(
                                                fixture.fixture_id,
                                                homeScore,
                                                awayScore
                                            )
                                        }
                                        disabled={
                                            busy
                                            || !canSave
                                        }
                                    >
                                        Save score
                                    </button>
                                </div>
                            </div>
                        );
                    }
                )}
            </div>

            <div className="paperTable">
                <table>
                    <thead>
                        <tr>
                            <th>Fixture</th>
                            <th>Score</th>
                            <th>Market</th>
                            <th>Pick</th>
                            <th>Bookmaker</th>
                            <th>Odds</th>
                            <th>Edge</th>
                            <th>Stake</th>
                            <th>Status</th>
                            <th>P&L</th>
                        </tr>
                    </thead>

                    <tbody>
                        {allBets.length > 0 ? (
                            allBets.map((bet) => (
                                <tr key={bet.id}>
                                    <td>
                                        {bet.home_team} vs{' '}
                                        {bet.away_team}
                                    </td>

                                    <td>
                                        {bet.home_score !==
                                            null
                                            && bet.away_score !==
                                            null
                                            ? `${bet.home_score}-${bet.away_score}`
                                            : '-'}
                                    </td>

                                    <td>
                                        {bet.market ===
                                            'match'
                                            ? '1X2'
                                            : 'O/U'}
                                    </td>

                                    <td>
                                        {
                                            bet.selection_label
                                        }
                                    </td>

                                    <td>
                                        {bet.bookmaker}
                                    </td>

                                    <td>
                                        {dec(bet.odds)}
                                    </td>

                                    <td>
                                        {pct(bet.edge)}
                                    </td>

                                    <td>
                                        {money(
                                            bet.stake
                                        )}
                                    </td>

                                    <td>
                                        {bet.status}
                                    </td>

                                    <td>
                                        {money(bet.pnl)}
                                    </td>
                                </tr>
                            ))
                        ) : (
                            <tr>
                                <td colSpan={10}>
                                    No paper bets
                                    saved yet.
                                </td>
                            </tr>
                        )}
                    </tbody>
                </table>
            </div>
        </section>
    );
}

export default function App() {
    const [fixtures, setFixtures] = useState<
        Fixture[]
    >([]);

    const [paperPortfolio, setPaperPortfolio] =
        useState<PaperPortfolio | null>(null);

    const [minimumEdge, setMinimumEdge] =
        useState(0);

    const [
        paperStartingBankroll,
        setPaperStartingBankroll,
    ] = useState(1000);

    const [
        paperMinimumEdge,
        setPaperMinimumEdge,
    ] = useState(3);

    const [
        paperStakePercent,
        setPaperStakePercent,
    ] = useState(2);

    const [paperMaxBets, setPaperMaxBets] =
        useState(10);

    const [
        paperIncludeMatch,
        setPaperIncludeMatch,
    ] = useState(true);

    const [
        paperIncludeTotals,
        setPaperIncludeTotals,
    ] = useState(true);

    const [status, setStatus] = useState(
        'Connecting…'
    );

    const [paperStatus, setPaperStatus] =
        useState('Paper bot ready');

    const [busy, setBusy] = useState(false);

    const loadPaper = async () => {
        const data =
            await getPaperPortfolio();

        setPaperPortfolio(data);
    };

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

        loadPaper().catch((error) => {
            setPaperStatus(
                error instanceof Error
                    ? error.message
                    : 'Paper bot load failed'
            );
        });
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

    const upload = async (file?: File) => {
        if (!file) {
            return;
        }

        setBusy(true);

        try {
            const result =
                await uploadCsv(file);

            await load();

            setStatus(
                `Imported ${result.odds_rows_imported} odds rows`
            );
        } catch (error) {
            setStatus(
                error instanceof Error
                    ? error.message
                    : 'Import failed'
            );
        } finally {
            setBusy(false);
        }
    };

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

    const runPaper = async (
        reset: boolean
    ) => {
        setBusy(true);

        try {
            const result =
                await runPaperBot({
                    starting_bankroll:
                        paperStartingBankroll,

                    minimum_edge:
                        paperMinimumEdge / 100,

                    stake_fraction:
                        paperStakePercent / 100,

                    max_bets:
                        paperMaxBets,

                    include_match:
                        paperIncludeMatch,

                    include_totals:
                        paperIncludeTotals,

                    reset,
                });

            setPaperPortfolio(
                result.portfolio
            );

            setPaperStatus(
                `Placed ${result.placed.length} paper bets from ${result.considered} qualifying selections`
            );
        } catch (error) {
            setPaperStatus(
                error instanceof Error
                    ? error.message
                    : 'Paper bot run failed'
            );
        } finally {
            setBusy(false);
        }
    };

    const resetPaper = async () => {
        setBusy(true);

        try {
            const result =
                await resetPaperBot(
                    paperStartingBankroll
                );

            setPaperPortfolio(result);

            setPaperStatus(
                'Paper bankroll reset'
            );
        } catch (error) {
            setPaperStatus(
                error instanceof Error
                    ? error.message
                    : 'Paper bot reset failed'
            );
        } finally {
            setBusy(false);
        }
    };

    const saveResult = async (
        fixtureId: string,
        homeScore: number,
        awayScore: number
    ) => {
        setBusy(true);

        try {
            const result =
                await saveMatchResult(
                    fixtureId,
                    homeScore,
                    awayScore
                );

            setPaperPortfolio(
                result.portfolio
            );

            setPaperStatus(
                `Score saved. Settled ${result.settled_count} paper bets`
            );
        } catch (error) {
            setPaperStatus(
                error instanceof Error
                    ? error.message
                    : 'Score save failed'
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
                <label className="upload">
                    <input
                        type="file"
                        accept=".csv"
                        disabled={busy}
                        onChange={(event) =>
                            upload(
                                event.target
                                    .files?.[0]
                            )
                        }
                    />

                    <span>
                        Import bookmaker CSV
                    </span>
                </label>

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

            <PaperBotPanel
                portfolio={
                    paperPortfolio
                }
                fixtures={fixtures}
                startingBankroll={
                    paperStartingBankroll
                }
                minimumEdge={
                    paperMinimumEdge
                }
                stakePercent={
                    paperStakePercent
                }
                maxBets={paperMaxBets}
                includeMatch={
                    paperIncludeMatch
                }
                includeTotals={
                    paperIncludeTotals
                }
                busy={busy}
                status={paperStatus}
                onStartingBankrollChange={
                    setPaperStartingBankroll
                }
                onMinimumEdgeChange={
                    setPaperMinimumEdge
                }
                onStakePercentChange={
                    setPaperStakePercent
                }
                onMaxBetsChange={
                    setPaperMaxBets
                }
                onIncludeMatchChange={
                    setPaperIncludeMatch
                }
                onIncludeTotalsChange={
                    setPaperIncludeTotals
                }
                onRun={runPaper}
                onReset={resetPaper}
                onSaveResult={
                    saveResult
                }
            />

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