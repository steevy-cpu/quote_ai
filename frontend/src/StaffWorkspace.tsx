import { useEffect, useState, type FormEvent } from 'react';
import { Badge, Field, InfoBox, SectionCard } from './components';
import { api, request } from './connectedApi';

type Summary = {
  proposal_id: string; customer_name: string; status: string; work: string[];
  total_cents: number; currency: string;
};
type Item = { service_id: string; quantity: string; unit: string; unit_price_cents: number; line_total_cents: number };
type Proposal = {
  proposal_id: string; version: number; status: string; title: string; scope: string; exclusions: string[];
  customer_request: { customer_name: string; customer_email: string; service_address?: string; message: string };
  citations: { chunk_id: string; source: string; text: string }[];
  quote: { items: Item[]; currency: string; total_cents: number };
};
const money = (amount: number, currency: string) => new Intl.NumberFormat('en-US', {
  style: 'currency', currency,
}).format(amount / 100);
const statusLabel = (status: string) => status === 'sent' ? 'Staged in local outbox' : status.replaceAll('_', ' ');

export default function StaffWorkspace() {
  const [key, setKey] = useState(''), [rows, setRows] = useState<Summary[] | null>(null);
  const [draft, setDraft] = useState<Proposal | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState('');

  async function inbox(event?: FormEvent) {
    event?.preventDefault();
    setBusy(true); setError('');
    try {
      setRows((await api('/api/proposals', key)).requests);
      setDraft(null);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  async function open(id: string) {
    setBusy(true); setError('');
    try { setDraft(await api('/api/proposals/' + encodeURIComponent(id), key)); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }

  function listing(title: string, items: Summary[]) {
    return <SectionCard title={title}>{items.length ? <ul className="request-list">{items.map(row =>
      <li key={row.proposal_id}><button type="button" disabled={busy} onClick={() => open(row.proposal_id)}>
        <span><strong>{row.customer_name}</strong><span>{row.work.join(' · ')}</span></span>
        <span><strong>{money(row.total_cents, row.currency)}</strong><Badge>{statusLabel(row.status)}</Badge></span>
      </button></li>)}</ul> : <p>No pending drafts.</p>}</SectionCard>;
  }
  return <main className="content connected">
    <header className="page-header"><h1>QuoteAI | Greenview staff workspace</h1>
      {rows && <a className="btn btn-secondary" href="/staff">Lock workspace</a>}</header>
    {error && <p role="alert">{error}</p>}
    {rows === null ? <SectionCard title="Staff sign in"><form onSubmit={inbox} className="connected-form">
      <Field label="Local staff review key"><input type="password" required autoComplete="off" value={key} onChange={e => setKey(e.target.value)}/></Field>
      <button className="btn btn-primary" disabled={busy}>Unlock workspace</button>
    </form></SectionCard> : draft ? <DraftReview initial={draft} staffKey={key} back={() => inbox()}/> : <>
      <button className="btn btn-secondary inbox-refresh" disabled={busy} onClick={() => inbox()}>Refresh requests</button>
      {listing('Pending drafts', rows.filter(r => r.status !== 'sent'))}
      {rows.some(r => r.status === 'sent') && listing('Local outbox', rows.filter(r => r.status === 'sent'))}
    </>}
  </main>;
}

function DraftReview({ initial, staffKey, back }: { initial: Proposal; staffKey: string; back: () => void }) {
  const [p, setProposal] = useState(initial), [title, setTitle] = useState(initial.title), [scope, setScope] = useState(initial.scope);
  const [pdf, setPdf] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState('');
  useEffect(() => () => { if (pdf) URL.revokeObjectURL(pdf); }, [pdf]);
  const path = '/api/proposals/' + encodeURIComponent(p.proposal_id);
  const changed = title.trim() !== p.title || scope.trim() !== p.scope;
  const staged = p.status === 'sent', reviewed = staged || p.status === 'approved';
  async function act(action: 'edit' | 'approve' | 'send' | 'pdf') {
    setBusy(true); setError('');
    try {
      if (action === 'pdf') {
        const response = await request(path + '/versions/' + p.version + '/pdf', staffKey);
        setPdf(URL.createObjectURL(await response.blob()));
      } else {
        const result = await api(path + '/' + action, staffKey, {
          version: p.version, ...(action === 'edit' ? { title, scope } : {}),
        });
        setProposal(result.proposal); setTitle(result.proposal.title); setScope(result.proposal.scope); setPdf('');
      }
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  return <>
    <button className="btn btn-secondary inbox-refresh" onClick={back} disabled={busy}>Back to requests</button>
    {error && <p role="alert">{error}</p>}
    <SectionCard title={p.title} aside={<Badge>{statusLabel(p.status)}</Badge>}>
      <p>{p.customer_request.customer_name} · {p.customer_request.customer_email}</p>
      {p.customer_request.service_address && <p>Service address: {p.customer_request.service_address}</p>}
      <p>Proposal {p.proposal_id} · Version {p.version}</p><p>{p.scope}</p>
      <details><summary>Original request</summary><p className="request-message">{p.customer_request.message}</p></details>
      <table className="connected-items"><thead><tr><th>Service</th><th>Quantity</th><th>Unit price</th><th>Amount</th></tr></thead>
        <tbody>{p.quote.items.map((item, i) => <tr key={i}><td>{item.service_id}</td><td>{item.quantity} {item.unit}</td>
          <td>{money(item.unit_price_cents, p.quote.currency)}</td><td>{money(item.line_total_cents, p.quote.currency)}</td></tr>)}</tbody></table>
      <div className="total-row"><span>Total</span><strong>{money(p.quote.total_cents, p.quote.currency)}</strong></div>
      {p.exclusions.map((line, i) => <p key={i}>Excluded: {line}</p>)}
    </SectionCard>
    <SectionCard title="Supporting policy">{p.citations.map(c => <article key={c.source + c.chunk_id}>
      <strong>{c.chunk_id} · {c.source}</strong><p>{c.text}</p></article>)}</SectionCard>
    <SectionCard title="Review proposal"><div className="connected-form">
      <Field label="Proposal title"><input value={title} maxLength={2500} onChange={e => setTitle(e.target.value)}/></Field>
      <Field label="Scope of work"><textarea value={scope} rows={3} maxLength={2500} onChange={e => setScope(e.target.value)}/></Field>
      <div className="action-buttons">
        <button className="btn btn-secondary" disabled={busy || !changed || !title.trim() || !scope.trim()} onClick={() => act('edit')}>Save new version</button>
        <button className="btn btn-secondary" disabled={busy || changed || reviewed} onClick={() => act('approve')}>Approve version {p.version}</button>
        <button className="btn btn-primary" disabled={busy || changed || !reviewed} onClick={() => act('send')}>{staged ? 'Retry staging' : 'Stage in local outbox'}</button>
      </div>
      {staged && <><div role="status"><InfoBox title="PDF staged in local outbox" tone="teal">Version {p.version} · {p.customer_request.customer_email}</InfoBox></div>
        <button className="btn btn-secondary" disabled={busy} onClick={() => act('pdf')}>Open staged PDF</button></>}
      {pdf && <><iframe className="staged-pdf" title="Staged proposal PDF" src={pdf}/>
        <a href={pdf} download="proposal.pdf">Download this PDF</a></>}
    </div></SectionCard>
  </>;
}
