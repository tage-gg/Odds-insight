const base = (import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '')) + '/api'
export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(base + path, {cache:'no-store', signal:AbortSignal.timeout(40000), ...options})
  const data = await response.json()
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Forespørselen feilet.')
  return data
}
export type Source = {id:string; name:string; state:string; updated:string|null; error:string|null}
export type Status = {black_login_pending:boolean; black_message:string|null; running:boolean; refreshing:boolean; sources:Source[]; problem:string|null;
  completed:string|null; next_fetch:string|null; interval:number; live:boolean}
type Ticket = {amount:string; currency:string}
export type Pick = {link:string|null;id:string; home:string; away:string; kickoff:string; selection:string; odds:number;
  edge:number; expires:string; references:number}
export type Account = {method:string; pending:boolean; message:string; checked:string|null;
  funds:{amount:string;currency:string;observed:string}|null}
export type Details = {account:Account|null;funds:{amount:string;currency:string;observed:string}|null; ticket:Ticket|null; picks:Pick[]; commission:number|null;
  orders:{created:string; fixture?:string; selection:string; odds:number; stake:string; currency:string; status:string; receipt?:string}[]}
