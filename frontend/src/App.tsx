import { useEffect, useRef, useState } from 'react';
import { getRecommendations, refreshRealOdds, refreshReddice, refreshMarathonbet, refreshBetInAsia, refreshNorskTipping } from './api';
import type { Recommendation, RecommendationFeed } from './types';

const euro = (value: number) => new Intl.NumberFormat('en-IE', { style: 'currency', currency: 'EUR' }).format(value);
const stakeLabel = (value: number) => value > 0 ? euro(value) : 'No stake (below €0.10)';

const formatEdge = (value: number) => `${value >= 0 ? '+' : ''}${(value * 100).toFixed(1)}%`;

const dateTime = (value: string) => new Date(value).toLocaleString([], {
    weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
});

function PickCard({ pick, disabled, expired }: { pick: Recommendation; disabled: boolean; expired: boolean }) {
    const [copyStatus, setCopyStatus] = useState('');
    const copy = async () => {
        try {
            await navigator.clipboard.writeText([
                `${pick.home_team} vs ${pick.away_team}`,
                `${pick.league} · ${dateTime(pick.kickoff)}`,
                `${pick.market}: ${pick.selection}`,
                `Bookmaker: ${pick.bookmaker}`,
                ...(expired ? ['EXPIRED SAVED PRICES — TESTING ONLY'] : []),
                `Estimated edge: ${formatEdge(pick.edge)}`,
                `Suggested stake: ${stakeLabel(pick.suggested_stake_eur)} (${euro(pick.reference_bankroll_eur)} reference bankroll)`,
            ].join('\n'));
            setCopyStatus('Selection copied');
        } catch {
            setCopyStatus('Could not copy. Select the details above to copy manually.');
        }
    };

    return (
        <article className="pickCard">
            <div className="matchHeader">
                <span className="league">{pick.league}</span>
                <time dateTime={pick.kickoff}>{dateTime(pick.kickoff)}</time>
            </div>
            {expired && <p className="expiredNotice">Expired saved prices · testing only<br /><small>Quote from {dateTime(pick.quote_observed_at)}</small></p>}
            <h2>{pick.home_team} <span>vs</span> {pick.away_team}</h2>
            <div className="selection">
                <span className="label">{pick.market}</span>
                <strong>{pick.selection}</strong>
            </div>
            <div className="pickMetrics">
                <div><span className="label">{expired ? 'Edge at saved price' : 'Estimated edge'}</span><strong>{formatEdge(pick.edge)}</strong></div>
                <div><span className="label">{expired ? 'Stake at saved price' : 'Suggested stake'}</span><strong>{stakeLabel(pick.suggested_stake_eur)}</strong><small>Based on a {euro(pick.reference_bankroll_eur)} bankroll · Full Kelly, €0.10 minimum</small></div>
            </div>
            <div className="placement">
                <div><span className="label">Find this selection at</span><b>{pick.bookmaker}</b></div>
                <button className="secondary" onClick={copy} disabled={disabled}>Copy selection <span aria-hidden="true">↗</span></button>
            </div>
            <a className="primary bookmakerLink" href={disabled || expired ? undefined : pick.bookmaker_url}
                target="_blank" rel="noopener noreferrer" aria-disabled={disabled || expired} tabIndex={disabled || expired ? -1 : undefined}>
                {expired ? 'Expired price · fetch latest odds to continue' : `Open ${pick.bookmaker} ↗`}
            </a>
            <div className="cardFoot">
                {pick.link_type === 'homepage' && <span>Opens the bookmaker homepage. Search for this match there.</span>}
                <span>Place manually in your bookmaker account</span>
                <span role="status">{copyStatus}</span>
            </div>
        </article>
    );
}

export default function App() {
    const [feed, setFeed] = useState<RecommendationFeed | null>(null);
    const [operation, setOperation] = useState<'fetch' | 'scan' | null>(null);
    const busy = operation !== null;
    const [notice, setNotice] = useState('');
    const [error, setError] = useState('');
    const [now, setNow] = useState(Date.now());
    const requestVersion = useRef(0);
    const scanning = useRef(false);
    const includeExpired = useRef(false);

    useEffect(() => {
        let active = true;
        const load = async () => {
            if (scanning.current) return;
            const version = ++requestVersion.current;
            try {
                const result = await getRecommendations(includeExpired.current);
                if (active && version === requestVersion.current) {
                    setFeed(result);
                    setError('');
                }
            } catch (cause) {
                if (active && version === requestVersion.current) {
                    setFeed(null);
                    setError(cause instanceof Error ? cause.message : 'Unable to load selections.');
                }
            }
        };
        void load();
        const poll = window.setInterval(load, 60_000);
        const clock = window.setInterval(() => setNow(Date.now()), 1_000);
        return () => { active = false; window.clearInterval(poll); window.clearInterval(clock); };
    }, []);

    const run = async (action: 'fetch' | 'scan') => {
        if (scanning.current) return;
        scanning.current = true;
        ++requestVersion.current;
        setOperation(action);
        includeExpired.current = action === 'scan';
        setError('');
        setNotice('');
        try {
            // Only this explicit action may request new data from The Odds API.
            const warnings: string[] = [];
            if (action === 'fetch') {
                const results = await Promise.allSettled([refreshRealOdds(), refreshReddice(), refreshMarathonbet(), refreshBetInAsia(), refreshNorskTipping()]);
                results.forEach((result, index) => {
                    if (result.status === 'rejected') warnings.push(`${['Odds API', 'RedDice', 'Marathonbet', 'BLACK', 'Norsk Tipping'][index]}: ${result.reason instanceof Error ? result.reason.message : 'Fetch failed'}`);
                });
            }
            setFeed(await getRecommendations(includeExpired.current));
            setNow(Date.now());
            setNotice(action === 'fetch'
                ? (warnings.length ? `Saved odds scanned. ${warnings.join(' · ')}` : 'Latest odds saved and shortlist updated. This fetch used API credits.')
                : 'Saved odds scanned. Expired prices are shown for testing only. No Odds API credits used.');
        } catch (cause) {
            setFeed(null);
            setError(cause instanceof Error ? cause.message : 'Could not update selections.');
        } finally {
            scanning.current = false;
            setOperation(null);
        }
    };

    const scan = () => run('scan');
    const fetchLatest = () => run('fetch');

    const picks = feed?.recommendations.filter(pick => feed.includes_expired || new Date(pick.expires_at).getTime() > now) ?? [];
    const expired = !!feed && feed.recommendations.length > 0 && picks.length === 0;
    const needsRefresh = feed?.needs_refresh || expired;

    return (
        <main>
            <header className="topbar">
                <a className="brand" href="/" aria-label="Odds Insight home"><span className="brandMark" aria-hidden="true">i</span> Odds Insight</a>
                <span className="mode"><span aria-hidden="true" /> Manual placement</span>
            </header>
            <section className="intro">
                <div><p className="eyebrow">YOUR BETTING SHORTLIST</p><h1>Found for your review.</h1><p>The bot finds selections. You decide what to place.</p></div>
                <div className="scanActions">
                    <div><button className="secondary" onClick={fetchLatest} disabled={busy}>{operation === 'fetch' ? 'Fetching latest odds…' : 'Fetch latest odds'}</button><small>Uses Odds API credits</small></div>
                    <div><button className="primary" onClick={scan} disabled={busy}>{operation === 'scan' ? 'Scanning saved odds…' : 'Scan saved odds'}</button><small>Includes expired prices for testing · no API credits</small></div>
                </div>
            </section>
            <div className="scanSummary" aria-live="polite">
                <span><b>{picks.length}</b> selections to review</span>
                <span>{feed ? `${feed.fixtures_checked} upcoming matches screened · ${feed.saved_fixtures} matches saved` : operation === 'fetch' ? 'Fetching current markets' : operation === 'scan' ? 'Scanning saved odds' : error ? 'Backend unavailable' : 'Connecting to the bot'}</span>
                <span>{feed?.last_fetched_at ? `Last fetched ${dateTime(feed.last_fetched_at)}` : 'No current scan'}</span>
            </div>
            {notice && <p className="actionNotice" role="status">{notice}</p>}
            {feed && <details className="connections" open>
                <summary>Your five bookmakers</summary>
                <div className="bookmakerConnections">{feed.bookmakers.map(book => <div key={book.id}>
                    <a href={book.url} target="_blank" rel="noopener noreferrer">{book.name} ↗</a>
                    <span>{book.status}</span>
                    <small>{book.fresh_quotes ? `${book.fresh_quotes} recent prices` : ['reddice', 'marathonbet', 'norsk_tipping'].includes(book.id) ? 'Public bookmaker odds · matched against reference markets' : book.id === 'betinasia' ? 'BLACK price stream · local session required' : book.feed_available ? 'Included when returned by The Odds API' : 'Needs an approved price feed'}</small>
                </div>)}</div>
                <p>Account balances and login sessions are not connected. Only selections priced at these bookmakers appear below.</p>
            </details>}
            {error && <div className="error" role="alert"><strong>Couldn’t update the shortlist.</strong><p>{error}</p><button className="secondary" onClick={scan} disabled={busy}>Retry local scan</button></div>}
            <section className="shortlist" aria-label="Selections to review" aria-busy={busy}>
                {picks.map(pick => <PickCard key={pick.id} pick={pick} disabled={busy} expired={new Date(pick.expires_at).getTime() <= now} />)}
                {!error && picks.length === 0 && <div className="empty">
                    <span className="emptyMark" aria-hidden="true">{busy || !feed ? '···' : '—'}</span>
                    <h2>{operation === 'fetch' ? 'Fetching latest odds' : busy ? 'Looking for selections' : !feed ? 'Loading your shortlist' : needsRefresh ? (feed?.saved_fixtures ? 'No current selections in saved data' : 'No saved odds yet') : 'No selections made the shortlist'}</h2>
                    <p>{operation === 'fetch' ? 'Requesting new markets from The Odds API.' : busy ? 'Checking saved matches locally. No provider requests.' : !feed ? 'Checking the bot’s latest findings.' : needsRefresh ? 'Use Scan saved odds to inspect stored prices, including expired ones. If no matches qualify, check the bookmaker connections and whether the matches have already started. Fetch latest odds requests new data and uses API credits.' : 'No qualifying selections at your five bookmakers. Check the connection statuses above and scan again when current prices are available.'}</p>
                </div>}
            </section>
            <aside className="manualNote"><span aria-hidden="true">↗</span><div><strong>Your account. Your final decision.</strong><p>Find the match, market and selection at the listed bookmaker. Check the current price and market terms there before placing a bet. Suggestions can expire or change.</p></div></aside>
            <footer>Odds Insight · No bets are placed by this app.</footer>
        </main>
    );
}
