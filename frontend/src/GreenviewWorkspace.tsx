import { useEffect, useState, type FormEvent } from 'react';
import { ClipboardList, FileText, ShieldCheck } from 'lucide-react';
import { Badge, Field, InfoBox, SectionCard } from './components';

type Item = { service_id: string; quantity: string; unit: string; unit_price_cents: number; line_total_cents: number };
type Chunk = { document_id: string; chunk_id: string; source: string; text: string };
type Proposal = {
  proposal_id: string; version: number; title: string; scope: string; status: string; citations: Chunk[];
  customer_request: { customer_name: string; customer_email: string };
  quote: { currency: string; items: Item[]; total_cents: number };
};
type Result = { proposal?: Proposal; question?: string; delivery?: { delivery_id: string }; error?: { code: string; message: string } };

async function api(path: string, data?: object, key?: string) {
  const response = await fetch(path, data ? {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(key ? { 'X-Review-Key': key } : {}) },
    body: JSON.stringify(data),
  } : {});
  if (!response.headers.get('content-type')?.includes('application/json')) throw Error('The local QuoteAI API is unavailable.');
  const payload = await response.json();
  if (!response.ok) throw Error(payload.error ? `${payload.error.code} · ${payload.error.message}` : 'The request failed.');
  return payload;
}

export default function GreenviewWorkspace() {
  const [requestId] = useState(() => crypto.randomUUID());
  const [name, setName] = useState(''), [email, setEmail] = useState('');
  const [history, setHistory] = useState<string[]>([]), [message, setMessage] = useState('');
  const [question, setQuestion] = useState(''), [proposal, setProposal] = useState<Proposal | null>(null);
  const [key, setKey] = useState(''), [title, setTitle] = useState(''), [delivery, setDelivery] = useState('');
  const [busy, setBusy] = useState(false), [error, setError] = useState('');

  function display(p: Proposal) {
    setProposal(p); setTitle(p.title); setDelivery('');
    window.history.replaceState(null, '', '#' + encodeURIComponent(p.proposal_id));
  }
  useEffect(() => {
    const id = window.location.hash.slice(1);
    if (!id) return;
    let active = true;
    setBusy(true);
    api('/api/proposals/' + encodeURIComponent(id))
      .then(p => { if (active) display(p); })
      .catch(e => { if (active) setError(e.message); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError('');
    const messages = [...history, message];
    try {
      const result: Result = await api('/api/intake', { request_id: requestId, name, email, messages });
      if (result.proposal) display(result.proposal);
      else if (result.question) {
        setHistory(messages); setQuestion(result.question); setMessage('');
      }
    } catch (e) { setError(String(e instanceof Error ? e.message : e)); }
    finally { setBusy(false); }
  }
  async function act(action: 'approve' | 'edit' | 'send') {
    if (!proposal) return;
    setBusy(true); setError('');
    try {
      const result: Result = await api(`/api/proposals/${proposal.proposal_id}/${action}`, {
        version: proposal.version, ...(action === 'edit' ? { title } : {}),
      }, key);
      if (result.proposal) display(result.proposal);
      if (result.delivery) setDelivery(result.delivery.delivery_id);
    } catch (e) { setError(String(e instanceof Error ? e.message : e)); }
    finally { setBusy(false); }
  }
  const money = (cents: number) => new Intl.NumberFormat('en-US', {
    style: 'currency', currency: proposal?.quote.currency || 'USD',
  }).format(cents / 100);
  const changed = proposal && title.trim() !== proposal.title;
  const reviewed = proposal && ['approved', 'sent'].includes(proposal.status);

  return <main className="content connected">
    <header className="page-header"><div><p className="eyebrow">GREENVIEW SERVICES</p>
      <h1>{proposal ? 'Proposal review' : 'Request a quote'}</h1></div>
      {(proposal || question) && <a className="btn btn-secondary" href={window.location.pathname}>New request</a>}
    </header>
    {error && <div role="alert"><InfoBox title="Request needs attention" tone="red">{error}</InfoBox></div>}
    {!proposal ? <SectionCard title="Customer request" icon={<ClipboardList size={18}/>}>
      <form onSubmit={submit} className="connected-form">
        <div className="field-grid"><Field label="Customer name" required><input required value={name} onChange={e => setName(e.target.value)} /></Field>
          <Field label="Customer email" required><input required type="email" value={email} onChange={e => setEmail(e.target.value)} /></Field></div>
        {history.map((m, i) => <p key={i}>{m}</p>)}
        {question && <div role="status"><InfoBox title="Clarification needed">{question}</InfoBox></div>}
        <Field label={question ? 'Clarification' : 'Requested work'} required hint={question ? undefined : 'Local rule-based intake. Include the service, quantity and unit.'}><textarea required rows={4} maxLength={2500} value={message} onChange={e => setMessage(e.target.value)} /></Field>
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Checking request…' : question ? 'Submit clarification' : 'Request proposal'}</button>
      </form>
    </SectionCard> : <>
      <SectionCard title={proposal.title} icon={<FileText size={18}/>} aside={<Badge>{proposal.status.replaceAll('_', ' ')}</Badge>}>
        <p>Proposal {proposal.proposal_id} · Version {proposal.version}</p>
        <p>{proposal.customer_request.customer_name} · {proposal.customer_request.customer_email}</p><p>{proposal.scope}</p>
        <table className="connected-items"><thead><tr><th>Service</th><th>Quantity</th><th>Unit price</th><th>Amount</th></tr></thead>
          <tbody>{proposal.quote.items.map((item, i) => <tr key={i}><td>{item.service_id.replaceAll('_',' ')}</td>
            <td>{item.quantity} {item.unit}</td><td>{money(item.unit_price_cents)}</td><td>{money(item.line_total_cents)}</td></tr>)}</tbody></table>
        <div className="total-row"><span>Total</span><strong>{money(proposal.quote.total_cents)}</strong></div>
      </SectionCard>
      <SectionCard title="Company policy citations">{proposal.citations.map(c => <article key={c.document_id + c.chunk_id}>
        <strong>{c.chunk_id} · {c.source}</strong><p>{c.text}</p></article>)}</SectionCard>
      <SectionCard title="Staff review" icon={<ShieldCheck size={18}/>}>
        <div className="connected-form">
          <Field label="Local staff review key"><input type="password" autoComplete="off" value={key} onChange={e => setKey(e.target.value)} /></Field>
          <Field label="Proposal title"><input value={title} maxLength={2500} onChange={e => setTitle(e.target.value)} /></Field>
          <div className="action-buttons">
            <button className="btn btn-secondary" disabled={busy || !key || !changed || !title.trim()} onClick={() => act('edit')}>Save new version</button>
            <button className="btn btn-secondary" disabled={busy || !key || !!changed || !!reviewed} onClick={() => act('approve')}>Approve version {proposal.version}</button>
            <button className="btn btn-primary" disabled={busy || !key || !!changed || !reviewed} onClick={() => act('send')}>{proposal.status === 'sent' ? 'Check delivery receipt' : 'Stage PDF in local outbox'}</button>
          </div>
          {delivery && <div role="status"><InfoBox title="PDF staged in the local outbox" tone="teal">Delivery {delivery}</InfoBox></div>}
        </div>
      </SectionCard>
    </>}
  </main>;
}
