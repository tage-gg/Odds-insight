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

export type MonitorStatus = {
    running: boolean;
    refreshing: boolean;
    interval_seconds: number;
    last_completed_at: string | null;
    errors: Record<string, string>;
    waiting: Record<string, string>;
    successful_sources: string[];
    pending_sources: string[];
};

export async function getMonitor(): Promise<MonitorStatus> {
    return (await check(await fetch(`${API}/api/monitor`, { cache: 'no-store' }))).json();
}

export async function setMonitoring(running: boolean): Promise<MonitorStatus> {
    return (await check(await fetch(`${API}/api/monitor/${running ? 'start' : 'stop'}`, { method: 'POST' }))).json();
}

export type AccountBalance = {
    id: string; name: string; amount: string | null; currency: string | null;
    checks_passed: boolean; source: 'browser' | 'manual' | null; observed_at: string | null;
    error: string | null; status: 'fresh' | 'stale' | 'error' | 'not_connected';
};

export async function getAccounts(): Promise<AccountBalance[]> {
    return (await check(await fetch(`${API}/api/accounts`, { cache: 'no-store' }))).json();
}

export type MarathonBotStatus = {
    mode: 'planning_only' | 'live'; submission_enabled: boolean; account_ready: boolean;
    needs_reconciliation: boolean;
    reason: string; kelly_fraction: number; interval_seconds: number;
    currency: string | null; max_stake_amount: string | null; min_stake_amount: string | null; next_plan_at: string | null;
    last_scan_at: string | null; last_result: string;
    events: { id: number; created_at: string; fixture_id: string; selection: string;
        decimal_odds: number; edge: number; bankroll_amount: string; stake_amount: string;
        currency: string;
        status: string; detail: string }[];
};

export async function getMarathonBot(): Promise<MarathonBotStatus> {
    return (await check(await fetch(`${API}/api/marathonbet-bot`, { cache: 'no-store' }))).json();
}

export async function reconcileMarathonBotEvent(id: number, result: 'placed' | 'not_placed'): Promise<MarathonBotStatus> {
    return (await check(await fetch(`${API}/api/marathonbet-bot/events/${id}/reconcile`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ result }), cache: 'no-store',
    }))).json();
}
