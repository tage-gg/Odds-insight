import { useEffect, useRef, useState } from 'react';
import { getRecommendations, getMonitor, setMonitoring, getAccounts } from './api';
import type { MonitorStatus, AccountBalance } from './api';
import type { Recommendation, RecommendationFeed } from './types';

const euro = (value: number) => new Intl.NumberFormat('en-IE', { style: 'currency', currency: 'EUR' }).format(value);
const stakeLabel = (value: number) => value > 0 ? euro(value) : 'No stake (below €0.10)';

const formatEdge = (value: number) => `${value >= 0 ? '+' : ''}${(value * 100).toFixed(Math.abs(value) < 0.001 ? 2 : 1)}%`;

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
                `Link: ${pick.bookmaker_url}`,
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
                {expired ? 'Expired price · fetch latest odds to continue' : pick.link_type === 'provider_link' ? `Open match at ${pick.bookmaker} ↗` : `Open ${pick.bookmaker} ↗`}
            </a>
            <div className="cardFoot">
                {pick.link_type === 'provider_link' ? <span>Opens this match. Select the market and outcome shown above.</span> : <span>Direct match link unavailable. Search for this match at the bookmaker.</span>}
                <span>Place manually in your bookmaker account</span>
                <span role="status">{copyStatus}</span>
            </div>
        </article>
    );
}

function AccountBalances() {
    const [accounts, setAccounts] = useState<AccountBalance[]>([]);
    const [error, setError] = useState('');
    useEffect(() => {
        let active = true;
        let timer: number;
        const load = async () => {
            try {
                const result = await getAccounts();
                if (active) { setAccounts(result); setError(''); }
            } catch {
                if (active) setError('Kunne ikke hente saldo. Tidligere viste beløp er ikke bekreftet.');
            } finally {
                if (active) timer = window.setTimeout(load, 10_000);
            }
        };
        void load();
        return () => { active = false; window.clearTimeout(timer); };
    }, []);
    return <details className="connections" open>
        <summary>Kontosaldo</summary>
        <p>Tilgjengelig saldo per konto og valuta. Innsatsforslagene bruker fortsatt referansebankroll, ikke disse beløpene.</p>
        {error && <p role="alert">{error}</p>}
        <div className="bookmakerConnections">{accounts.map(account => <div key={account.id}>
            <strong>{account.name}</strong>
            <span>{account.amount === null ? 'Saldo ukjent' : `${account.amount} ${account.currency}`}</span>
            <small>{error ? 'Ikke bekreftet' : account.status === 'not_connected' ? 'Ikke tilkoblet' : account.status === 'error' ? 'Synkronisering feilet · siste kjente saldo' : account.status === 'stale' ? 'Utdatert · siste kjente saldo' : 'Nylig avlest'}
                {account.source === 'manual' ? ' · manuelt registrert' : account.source === 'browser' ? ' · lokal nettleser' : ''}</small>
            {!error && account.checks_passed && <small>Automatisk kontroll: innloggingsfelt, valuta og beløpsformat OK</small>}
            {account.observed_at && <small>Sist lest: {dateTime(account.observed_at)}</small>}
            {account.error && <small>{account.error}</small>}
        </div>)}</div>
        <p>Oppsett og innlogging: følg ACCOUNT_BALANCES_SETUP.md i prosjektmappen. Saldosynkronisering kjøres separat fra oddsovervåkingen.</p>
    </details>;
}

export default function App() {
    const [feed, setFeed] = useState<RecommendationFeed | null>(null);
    const [monitor, setMonitor] = useState<MonitorStatus | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [now, setNow] = useState(Date.now());
    const requestVersion = useRef(0);
    const acting = useRef(false);

    useEffect(() => {
        let active = true;
        let timer: number;
        const load = async () => {
            const version = requestVersion.current;
            try {
                const [result, status] = await Promise.all([getRecommendations(), getMonitor()]);
                if (active && version === requestVersion.current && !acting.current) {
                    setFeed(result);
                    setMonitor(status);
                    setError('');
                }
            } catch (cause) {
                if (active && version === requestVersion.current && !acting.current) {
                    setError(cause instanceof Error ? cause.message : 'Unable to load selections.');
                }
            } finally {
                if (active) timer = window.setTimeout(load, 5_000);
            }
        };
        void load();
        const clock = window.setInterval(() => setNow(Date.now()), 1_000);
        return () => { active = false; window.clearTimeout(timer); window.clearInterval(clock); };
    }, []);

    const toggleMonitoring = async (running: boolean) => {
        if (acting.current) return;
        acting.current = true;
        ++requestVersion.current;
        setBusy(true);
        setError('');
        try {
            setMonitor(await setMonitoring(running));
            setFeed(await getRecommendations());
            setNow(Date.now());
        } catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Could not update monitoring.');
        } finally {
            acting.current = false;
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
                <div className="scanActions">
                    <div><button className="primary" onClick={() => void toggleMonitoring(!monitor?.running)} disabled={busy}>
                        {busy ? 'Updating…' : monitor?.running ? 'Stop monitoring' : 'Fetch latest odds'}
                    </button><small>{monitor?.running ? 'Monitoring bookmaker prices in the background' : 'Fetch directly from bookmakers and start monitoring'}</small></div>
                </div>
            </section>
            <div className="scanSummary" aria-live="polite">
                <span><b>{picks.length}</b> positive-edge selections</span>
                <span>{feed ? `${feed.saved_fixtures} bookmaker matches saved · ${feed.fixtures_checked} with comparison markets` : 'Connecting to the bot'}</span>
                <span>{feed?.last_fetched_at ? `Latest bookmaker price ${dateTime(feed.last_fetched_at)}` : 'No bookmaker prices saved'}</span>
            </div>
            <p className="actionNotice" role="status">{monitor?.refreshing ? 'Fetching current bookmaker prices…' : monitor?.running ? `Monitoring active. Next fetch within ${monitor.interval_seconds} seconds after each completed round. Results update automatically.` : 'Monitoring stopped. Fetch latest odds to start.'}</p>
            {monitor && Object.keys(monitor.errors).length > 0 && <div className="error" role="status">
                <strong>Errors in the last completed fetch{monitor.last_completed_at ? ` · ${dateTime(monitor.last_completed_at)}` : ''}</strong>
                {Object.entries(monitor.errors).map(([name, detail]) => <p key={name}><b>{name}:</b> {detail}</p>)}
                <p>{monitor.successful_sources?.length ? `Updated successfully: ${monitor.successful_sources.join(', ')}.` : 'No source updated successfully in that round.'} {monitor.running ? 'Monitoring will retry automatically.' : 'Monitoring is stopped.'} Old prices expire automatically.</p>
            </div>}
            {monitor && Object.keys(monitor.waiting ?? {}).length > 0 && <p className="actionNotice" role="status">
                Waiting: {Object.entries(monitor.waiting).map(([name, reason]) => `${name}: ${reason}`).join(' · ')}
            </p>}
            {feed && <details className="connections" open>
                <summary>Bookmaker connections</summary>
                <div className="bookmakerConnections">{feed.bookmakers.map(book => <div key={book.id}>
                    <a href={book.url} target="_blank" rel="noopener noreferrer">{book.name} ↗</a>
                    <span>{book.status}</span>
                    <small>{book.reference_only ? `Edge reference only · delayed guest feed · ${book.fresh_quotes} valid prices` : book.fresh_quotes ? `${book.fresh_quotes} recent prices` : book.id === 'polymarket' ? 'Full-time 1X2 · ask prices after taker fees' : book.id === 'betway' ? 'All football leagues · upcoming full-time 1X2' : ['reddice', 'marathonbet', 'norsk_tipping', 'coolbet'].includes(book.id) ? 'Public bookmaker odds · matched against reference markets' : book.id === 'betinasia' ? 'BLACK price stream · local session required' : 'Direct feed not connected'}</small>
                </div>)}</div>
                <p>Pinnacle and Betfair Exchange contribute only to edge calculations; they never appear as recommended bookmakers.</p>
            </details>}
            <AccountBalances />
            {error && <div className="error" role="alert"><strong>Couldn’t update the shortlist.</strong><p>{error}</p></div>}
            <section className="shortlist" aria-label="Selections to review" aria-busy={busy}>
                {picks.map(pick => <PickCard key={pick.id} pick={pick} disabled={busy} expired={new Date(pick.expires_at).getTime() <= now} />)}
                {!error && picks.length === 0 && <div className="empty">
                    <span className="emptyMark" aria-hidden="true">{busy || !feed ? '···' : '—'}</span>
                    <h2>{monitor?.refreshing ? 'Fetching latest odds' : !feed ? 'Loading your shortlist' : 'No verified positive-edge selections yet'}</h2>
                    <p>{!monitor?.running ? 'Start monitoring to fetch current matches directly from bookmakers.' : needsRefresh ? 'Waiting for enough fresh comparison prices for the same match. A selection needs three other bookmaker families before its edge can be estimated.' : 'Current prices have no qualifying positive edge. The shortlist updates automatically when prices change.'}</p>
                </div>}
            </section>
            <aside className="manualNote"><span aria-hidden="true">↗</span><div><strong>Your account. Your final decision.</strong><p>Find the match, market and selection at the listed bookmaker. Check the current price and market terms there before placing a bet. Suggestions can expire or change.</p></div></aside>
            <footer>Odds Insight · No bets are placed by this app.</footer>
        </main>
    );
}
