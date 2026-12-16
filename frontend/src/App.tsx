import {useEffect, useState, useRef} from 'react'
import {request, type Details, type Pick, type Source, type Status} from './api'

const time = (iso:string|null) => iso ? new Date(iso).toLocaleTimeString('nb-NO') : '–'
const date = (iso:string) => new Date(iso).toLocaleString('nb-NO',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})
const number = (n:number) => n.toLocaleString('nb-NO',{minimumFractionDigits:2,maximumFractionDigits:3})

function Panel({source, status}:{source:Source; status:Status}) {
  const [data,setData] = useState<Details>()
  const [notice,setNotice] = useState('')
  const [failed,setFailed] = useState(false)
  const [busy,setBusy] = useState(false)
  const [review,setReview] = useState<{pick:Pick;checked:string}>()
  const [version,reload] = useState(0)
  useEffect(()=>{
    const controller = new AbortController()
    const timer = window.setTimeout(()=>{controller.abort();setFailed(true)},8000)
    setFailed(false)
    request<Details>('/sources/'+source.id,{signal:controller.signal})
      .then(d=>{if(!controller.signal.aborted) setData(d)})
      .catch(()=>{if(!controller.signal.aborted) setFailed(true)})
      .finally(()=>clearTimeout(timer))
    return ()=>{clearTimeout(timer);controller.abort()}
  },[source.id,source.state,status.completed,status.running,version])
  useEffect(()=>{
    if(!data?.account?.pending || !status.running) return
    const timer=window.setTimeout(()=>reload(n=>n+1),2500)
    return ()=>clearTimeout(timer)
  },[data,status.running])
  async function check(path:string){
    setBusy(true)
    setNotice('')
    try {
      await request('/sources/'+source.id+'/'+path,{method:'POST'})
    } catch(e) {
      setNotice(e instanceof Error ? e.message : 'Kontrollen feilet.')
    } finally {setBusy(false);reload(n=>n+1)}
  }
  async function verify(p:Pick){
    setBusy(true)
    setNotice('Kontrollerer pris hos '+source.name+' …')
    reload(n=>n+1)
    try {
      const result=await request<{pick:Pick;checked:string}>('/sources/'+source.id+'/review/'+p.id,{method:'POST'})
      setReview(result)
      setNotice('')
    } catch(e) {
      setNotice(e instanceof Error ? e.message : 'Prisen kunne ikke bekreftes.')
    } finally {setBusy(false);reload(n=>n+1)}
  }
  async function record(event:React.FormEvent<HTMLFormElement>){
    event.preventDefault()
    if(!review || busy) return
    const form=new FormData(event.currentTarget)
    const values=Object.fromEntries(form.entries())
    setBusy(true)
    try {
      await request('/sources/'+source.id+'/receipts',{method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({...values,id:review.pick.id})})
      setNotice('Kvitteringen er lagret i historikken.')
      setReview(undefined)
      reload(n=>n+1)
    } catch(e) {setNotice(e instanceof Error ? e.message : 'Kvitteringen kunne ikke lagres.')}
    finally {setBusy(false)}
  }
  async function login(){
    setBusy(true)
    setNotice('')
    try {
      await request('/sources/betinasia/login',{method:'POST'})
    } catch {
      setNotice('Klarte ikke å starte innloggingen. Sjekk at backend kjører.')
    } finally {setBusy(false)}
  }
  async function confirm(p:Pick){
    const t = data?.ticket
    if(!t || busy || !window.confirm(`Send ekte spill på Betfair?\n${p.home} – ${p.away}\n${p.selection} · ${number(p.odds)}\nInnsats ${t.amount} ${t.currency}`)) return
    setBusy(true)
    try {
      const order = await request<{status:string}>('/sources/betfair/confirm',{
        method:'POST',headers:{'Content-Type':'application/json','X-Confirm':p.id},body:JSON.stringify({...t,id:p.id})})
      setNotice(order.status === 'Uavklart' ? 'Uavklart ordre. Kontroller Betfair før nye spill.' : order.status)
    } catch(e) {
      setNotice((e instanceof Error ? e.message : '') + ' Sjekk ordrehistorikken hos Betfair.')
    } finally {setBusy(false); reload(n=>n+1)}
  }
  const picks = data?.picks.filter(p=>Date.parse(p.expires)>Date.now()) ?? []
  return <section className="panel" aria-label={source.name}>
    {source.error && <p className={source.state==='Ingen odds'?'coverage':'alert'}>{source.error}</p>}
    {source.id==='betinasia' && status.running && <div className="black-session">
      {status.black_message && <p role="status">{status.black_message}</p>}
      {!status.black_login_pending && <>
        {data?.funds && source.state!=='Error' ?
          <p>Saldo ved innlogging {date(data.funds.observed)} · {data.funds.amount} {data.funds.currency}</p> :
          <p>Ingen bekreftet saldo fra denne innloggingen.</p>}
        <button disabled={busy} onClick={login}>Logg inn på BLACK</button>
      </>}
    </div>}
    {data?.account && status.running && <section className="account">
      <strong>{data.account.method}</strong>
      <p role="status">{data.account.message} {data.account.checked && !data.account.pending && '· '+date(data.account.checked)}</p>
      {data.account.funds && <p>Sist avlest saldo · {data.account.funds.amount} {data.account.funds.currency}</p>}
      <div className="actions">
        <button disabled={busy || data.account.pending} onClick={()=>check('account')}>
          {data.account.pending?'Kontroll pågår …':data.account.method==='Kontovindu'?'Åpne kontovindu':'Kontroller saldo'}
        </button>
        {source.id==='reddice' && <>
          <button disabled={busy} onClick={()=>check('safari')}>Åpne i Safari</button>
          <a href="https://reddice.com/no/logg-inn" target="_blank" rel="noopener noreferrer">Åpne i ny fane</a>
        </>}
        {source.id==='betfair' && <button disabled={busy || data.account.pending} onClick={()=>check('account?login=true')}>Logg inn på Betfair</button>}
      </div>
      {source.id==='reddice' ? <small>Kun kontovinduet kan lese saldo automatisk. I Safari eller en ny fane sjekker du saldoen selv.</small>
        : data.account.method==='Kontovindu' && <small>Logg inn ved behov. Vinduet lukkes etter kontrollen. Saldo vises bare når den kan bekreftes.</small>}
    </section>}
    {review && <form className="receipt" onSubmit={record}>
      <h3>{review.pick.home} – {review.pick.away}</h3>
      <p>{review.pick.selection} · Odds {number(review.pick.odds)} kontrollert kl. {time(review.checked)}</p>
      <p>Kontroller prisen på nytt hos bookmakeren. Registrer kun et spill du allerede har fått kvittering for. Skjemaet sender ingen ordre.</p>
      {review.pick.link && <a href={review.pick.link} target="_blank" rel="noreferrer">Åpne kampen hos {source.name} ↗</a>}
      <div className="fields">
        <label>Kvitteringsnummer<input name="receipt" required maxLength={100}  /></label>
        <label>Faktisk odds<input name="odds" type="number" step="any" required min="1.00000001" max="1000" /></label>
        <label>Innsats<input name="stake" type="number" step="0.00000001" min="0.00000001" required /></label>
        <label>Valuta<select name="currency" required defaultValue=""><option value="">Velg…</option>
          {['NOK','EUR','USD','pUSD','USDC','GBP','SEK','DKK',...(source.id==='cloudbet'?['BTC','ETH','USDT','LTC','DOGE','XRP','SOL','BCH','TRX']:[])].map(c=><option key={c}>{c}</option>)}</select></label>
      </div>
      <div className="actions">
        <button disabled={busy}>Lagre kvittering</button>
        <button disabled={busy} type="button" onClick={()=>setReview(undefined)}>Avbryt</button>
      </div>
    </form>}
    <h3>Spillforslag</h3>
    {notice && <p role="status">{notice}</p>}
    {failed ? <button onClick={()=>reload(n=>n+1)}>Prøv å hente detaljer igjen</button> :
     !status.running ? <p>Henting er stoppet.</p> :
     status.refreshing || !data ? <p>Henter nye priser og sammenligner kamper …</p> :
     !picks.length ? <p>Ingen aktuelle forslag. Hver kamp trenger ferske 1X2-odds fra minst tre andre kilder.</p> :
     <>
       <p>{data.ticket ? 'Du må bekrefte hvert spill. Saldo sjekkes ved innsending.' : 'Kun analyse. Ingen spill sendes.'}
       {source.id==='betfair' && (data.commission===null ? ' Edge før provisjon.' : ` Provisjon ${number(100*data.commission)} %.`)}</p>
       {picks.map(p=><article key={p.id}>
         <div><strong>{p.home} – {p.away}</strong><small>{date(p.kickoff)} · {p.references} referanser</small></div>
         <div><small>Utfall</small>{p.selection}</div>
         <div><small>Odds</small>{number(p.odds)}</div>
         <div><small>Edge</small>+{number(100*p.edge)} %</div>
         <div className="actions">
           <button disabled={busy || !!review} onClick={()=>verify(p)}>{data.account?'Sjekk odds og konto':'Sjekk odds'}</button>
           {data.ticket && <button disabled={busy || !!review} onClick={()=>confirm(p)}>Bekreft {data.ticket.amount} {data.ticket.currency}</button>}
         </div>
       </article>)}
     </>}
    {!!data?.orders.length && <><h3>Spillhistorikk</h3>
      {data.orders.map((o,i)=><article key={i}>
        <div>{o.fixture} {o.selection}<small>{date(o.created)} {o.receipt}</small></div>
        <span>{number(o.odds)}</span><span>{o.stake} {o.currency}</span><strong>{o.status}</strong>
      </article>)}</>}
  </section>
}

export default function App(){
  const [status,setStatus]=useState<Status>()
  const [open,setOpen]=useState('')
  const [offline,setOffline]=useState(false)
  const [busy,setBusy]=useState(false)
  const seq=useRef(0)
  useEffect(()=>{
    let timer:number
    const poll=async()=>{
      if(document.hidden || busy) return
      const id=++seq.current
      try {
        const next=await request<Status>('/monitor',{signal:AbortSignal.timeout(4500)})
        if(id===seq.current){setStatus(next);setOffline(false)}
      } catch {if(id===seq.current)setOffline(true)}
      if(id===seq.current) timer=window.setTimeout(poll,5000)
    }
    const resume=()=>{clearTimeout(timer); void poll()}
    resume()
    document.addEventListener('visibilitychange',resume)
    return ()=>{seq.current++; clearTimeout(timer);document.removeEventListener('visibilitychange',resume)}
  },[busy])
  async function toggle(){
    setBusy(true)
    try {
      setStatus(await request<Status>('/monitor/'+(status?.running?'stop':'start'),{method:'POST'}))
      setOffline(false)
    } catch {setOffline(true)}
    finally {setBusy(false)}
  }
  return <main>
    <header><div className="brand"><svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="#b7f5c8"/><path d="M8 22V16M16 22V9M24 22V13" stroke="#143a30" strokeWidth="4" strokeLinecap="round"/>
    </svg>Odds Insight</div><span>{offline?'Frakoblet':!status?'Kobler til …':status.live?'Betfair · Ekte spill med bekreftelse':'Kun analyse'}</span></header>
    <div className="title"><div><h1>Bookmakere</h1>
     <p>{offline?'Ingen kontakt med backend. Sjekk at den kjører på port 8000.':
       !status?'Venter på backend …':!status.running?'Automatisk henting er stoppet.':
       `Hvert ${status.interval}. sekund  ·  ${status.refreshing?'Henter odds …':'Neste runde kl. '+time(status.next_fetch)}`}</p></div>
     {status&&!offline&&<button className="control" disabled={busy} onClick={toggle}>{status.running?'Stopp henting':'Start henting'}</button>}
    </div>
    {!offline && status && <>
      {status.problem && <p role="alert">{status.problem}</p>}
      <div className="list">
        <div className="row labels"><span>Kilde</span><span>Sist hentet</span><span>Status</span></div>
        {status.sources.map(s=><div key={s.id} className="entry">
          <button className="row" aria-expanded={open===s.id} onClick={()=>setOpen(open===s.id?'':s.id)}>
            <strong>{s.name}</strong><span className="clock">{time(s.updated)}</span>
            <span className={'badge '+(s.state==='Ingen odds'?'coverage':s.state)}>{s.state}</span><span className="chevron">›</span>
          </button>
          {open===s.id&&<Panel source={s} status={status}/>}
        </div>)}
      </div>
      <footer>Velg en bookmaker for å se spillforslag og eventuell historikk.</footer>
    </>}
  </main>
}
