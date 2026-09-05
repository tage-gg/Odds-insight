import type {
    Fixture,
    MatchResultSaveResult,
    PaperBotRunRequest,
    PaperBotRunResult,
    PaperPortfolio,
} from './types';

const API = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

async function check(r: Response) {
    if (!r.ok) {
        const b = await r.json().catch(() => ({}));
        throw new Error(b.detail ?? `Request failed: ${r.status}`);
    }
    return r;
}

export async function getFixtures(): Promise<Fixture[]> {
    return (await check(await fetch(`${API}/api/fixtures`))).json();
}

export async function uploadCsv(file: File) {
    const f = new FormData();
    f.append('file', file);
    return (await check(await fetch(`${API}/api/import/csv`, { method: 'POST', body: f }))).json();
}

export async function resetDemo() {
    await check(await fetch(`${API}/api/reset-demo`, { method: 'POST' }));
}

export async function refreshRealOdds() {
    return (await check(await fetch(`${API}/api/refresh-real-odds`, { method: 'POST' }))).json();
}

export async function getPaperPortfolio(): Promise<PaperPortfolio> {
    return (await check(await fetch(`${API}/api/paper-bot`))).json();
}

export async function runPaperBot(
    request: PaperBotRunRequest
): Promise<PaperBotRunResult> {
    return (
        await check(
            await fetch(`${API}/api/paper-bot/run`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(request),
            })
        )
    ).json();
}

export async function resetPaperBot(
    startingBankroll: number
): Promise<PaperPortfolio> {
    return (
        await check(
            await fetch(`${API}/api/paper-bot/reset`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    starting_bankroll: startingBankroll,
                }),
            })
        )
    ).json();
}

export async function saveMatchResult(
    fixtureId: string,
    homeScore: number,
    awayScore: number
): Promise<MatchResultSaveResult> {
    return (
        await check(
            await fetch(`${API}/api/match-results`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    fixture_id: fixtureId,
                    home_score: homeScore,
                    away_score: awayScore,
                }),
            })
        )
    ).json();
}
