import type { RecommendationFeed } from './types';

const API = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

async function check(response: Response) {
    if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === 'string' ? body.detail : `Request failed: ${response.status}`);
    }
    return response;
}

export async function getRecommendations(): Promise<RecommendationFeed> {
    return (await check(await fetch(`${API}/api/recommendations`, { cache: 'no-store' }))).json();
}

export async function refreshRealOdds() {
    await check(await fetch(`${API}/api/refresh-real-odds`, { method: 'POST' }));
}
