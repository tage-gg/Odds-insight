import type { Fixture } from './types';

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
