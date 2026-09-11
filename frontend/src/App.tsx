import { useEffect, useRef, useState } from 'react';
import { getRecommendations, refreshRealOdds, prepareRecommendation } from './api';
import type { Recommendation, RecommendationFeed } from './types';

const dateTime = (value: string) => new Date(value).toLocaleString([], {
    weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
});

function PickCard({ pick, disabled }: { pick: Recommendation; disabled: boolean }) {
    const [copyStatus, setCopyStatus] = useState('');
    const [prepared, setPrepared] = useState<Recommendation | null>(null);
    const [preparing, setPreparing] = useState(false);
    const [reviewError, setReviewError] = useState('');
    const [confirmed, setConfirmed] = useState(false);
    const review = async () => {
        setPreparing(true);
        setPrepared(null);
        setConfirmed(false);
        setReviewError('');
        try {
            const result = await prepareRecommendation(pick.id);
            setPrepared(result.recommendation);
        } catch (cause) {
            setReviewError(cause instanceof Error ? cause.message : 'Could not prepare this selection.');
        } finally {
            setPreparing(false);
        }
    };
    const copy = async () => {
        try {
            await navigator.clipboard.writeText([
                `${pick.home_team} vs ${pick.away_team}`,
                `${pick.league} · ${dateTime(pick.kickoff)}`,
                `${pick.market}: ${pick.selection}`,
                `Bookmaker: ${pick.bookmaker}`,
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
            <h2>{pick.home_team} <span>vs</span> {pick.away_team}</h2>
            <div className="selection">
                <span className="label">{pick.market}</span>
                <strong>{pick.selection}</strong>
            </div>
            <div className="placement">
                <div><span className="label">Find this selection at</span><b>{pick.bookmaker}</b></div>
                <button className="secondary" onClick={copy} disabled={disabled}>Copy selection <span aria-hidden="true">↗</span></button>
            </div>
            <button className="primary reviewButton" onClick={review} disabled={disabled || preparing}>
                {preparing ? 'Checking selection…' : 'Review & open bookmaker'}
            </button>
            {reviewError && <p className="reviewError" role="alert">{reviewError}</p>}
            {prepared && <section className="reviewPanel" aria-label="Verify selection">
                <strong>Verify before continuing</strong>
                <p>{prepared.home_team} vs {prepared.away_team}<br />{prepared.market}<br /><b>{prepared.selection}</b></p>
                <p>Quote observed {dateTime(prepared.quote_observed_at)}. The check uses the latest saved data. Confirm the current price, stake and market terms at {prepared.bookmaker}.</p>
                {prepared.link_type === 'homepage' && <p>No direct event link is available. The link opens the bookmaker homepage; search for this match.</p>}
                <label className="confirmSelection"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} /> I checked the match, market and selection.</label>
                {confirmed && <a className="primary bookmakerLink" href={prepared.bookmaker_url} target="_blank" rel="noopener noreferrer">Open {prepared.bookmaker} to place ↗</a>}
                <small>Opening this link does not place a bet. Complete the final confirmation in your bookmaker account.</small>
            </section>}
            <div className="cardFoot">
                <span>Place manually in your bookmaker account</span>
                <span role="status">{copyStatus}</span>
            </div>
        </article>
    );
}

export default function App() {
    const [feed, setFeed] = useState<RecommendationFeed | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [now, setNow] = useState(Date.now());
    const requestVersion = useRef(0);
    const scanning = useRef(false);

    useEffect(() => {
        let active = true;
        const load = async () => {
            if (scanning.current) return;
            const version = ++requestVersion.current;
            try {
                const result = await getRecommendations();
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

    const scan = async () => {
        scanning.current = true;
        ++requestVersion.current;
        setBusy(true);
        setError('');
        setFeed(null);
        try {
            await refreshRealOdds();
            setFeed(await getRecommendations());
            setNow(Date.now());
        } catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Scan failed. Please try again.');
        } finally {
            scanning.current = false;
            setBusy(false);
        }
    };

    const picks = feed?.recommendations.filter(pick => new Date(pick.expires_at).getTime() > now) ?? [];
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
                <button className="primary" onClick={scan} disabled={busy}>{busy ? 'Scanning matches…' : 'Scan for selections'} <span aria-hidden="true">↗</span></button>
            </section>
            <div className="scanSummary" aria-live="polite">
                <span><b>{picks.length}</b> selections to review</span>
                <span>{feed ? `${feed.fixtures_checked} upcoming matches screened` : busy ? 'Fetching current markets' : 'Connecting to the bot'}</span>
                <span>{feed?.last_fetched_at ? `Last fetched ${dateTime(feed.last_fetched_at)}` : 'No current scan'}</span>
            </div>
            {feed && <details className="connections" open>
                <summary>Your five bookmakers</summary>
                <div className="bookmakerConnections">{feed.bookmakers.map(book => <div key={book.id}>
                    <a href={book.url} target="_blank" rel="noopener noreferrer">{book.name} ↗</a>
                    <span>{book.status}</span>
                    <small>{book.fresh_quotes ? `${book.fresh_quotes} recent prices` : book.feed_available ? 'Included when returned by The Odds API' : 'Needs an approved price feed'}</small>
                </div>)}</div>
                <p>Account balances and login sessions are not connected. Only selections priced at these bookmakers appear below.</p>
            </details>}
            {error && <div className="error" role="alert"><strong>Couldn’t update the shortlist.</strong><p>{error}</p><button className="secondary" onClick={scan} disabled={busy}>Try again</button></div>}
            <section className="shortlist" aria-label="Selections to review" aria-busy={busy}>
                {picks.map(pick => <PickCard key={pick.id} pick={pick} disabled={busy} />)}
                {!error && picks.length === 0 && <div className="empty">
                    <span className="emptyMark" aria-hidden="true">{busy || !feed ? '···' : '—'}</span>
                    <h2>{busy ? 'Looking for selections' : !feed ? 'Loading your shortlist' : needsRefresh ? 'Start with a fresh scan' : 'No selections made the shortlist'}</h2>
                    <p>{busy ? 'Checking upcoming matches across your configured competitions.' : !feed ? 'Checking the bot’s latest findings.' : needsRefresh ? 'Scan current markets to find upcoming matches to review.' : 'No qualifying selections at your five bookmakers. Check the connection statuses above and scan again when current prices are available.'}</p>
                </div>}
            </section>
            <aside className="manualNote"><span aria-hidden="true">↗</span><div><strong>Your account. Your final decision.</strong><p>Find the match, market and selection at the listed bookmaker. Check the current price and market terms there before placing a bet. Suggestions can expire or change.</p></div></aside>
            <footer>Odds Insight · No bets are placed by this app.</footer>
        </main>
    );
}
