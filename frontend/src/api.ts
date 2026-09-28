import type { RecommendationFeed } from './types';

const API = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

async function check(response: Response) {
    if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === 'string' ? body.detail : `Request failed: ${response.status}`);
    }
    return response;
}

export async function getRecommendations(includeExpired = false): Promise<RecommendationFeed> {
    return (await check(await fetch(`${API}/api/recommendations${includeExpired ? "?include_expired=true" : ""}`, { cache: 'no-store' }))).json();
}

export async function refreshRealOdds() {
    await check(await fetch(`${API}/api/refresh-real-odds`, { method: 'POST' }));
}

export async function refreshReddice() {
    await check(await fetch(`${API}/api/reddice/refresh`, { method: 'POST' }));
}

export async function refreshMarathonbet() {
    await check(await fetch(`${API}/api/marathonbet/refresh`, { method: 'POST' }));
}

export async function refreshBetInAsia() {
    await check(await fetch(`${API}/api/betinasia/refresh`, { method: 'POST' }));
}

export async function refreshNorskTipping() {
    await check(await fetch(`${API}/api/norsk_tipping/refresh`, { method: 'POST' }));
}
