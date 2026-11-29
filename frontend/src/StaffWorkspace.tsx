import { useEffect, useState, type FormEvent } from 'react';
import { ArrowRight, BookOpen, ClipboardList, SlidersHorizontal, Database, DollarSign, FileCheck2, FileText, Inbox, LayoutDashboard, Link2, LockKeyhole, RefreshCw, Send, ShieldCheck } from 'lucide-react';
import { PageHeader, RequestRow, StatCard, WorkspaceLayout, type NavigationItem } from './WorkspaceLayout';
import { Badge, Field, InfoBox, SectionCard } from './components';
import { CompanyRates, Integrations, rateLabel, serviceName, unitName } from './StaffTools';
import QuoteFormSharing from './QuoteFormSharing';
import { api, request } from './connectedApi';

type Summary = {
  proposal_id: string | null; request_id: string; messages: string[]; question: string | null; customer_name: string; status: string; work: string[];
  total_cents: number | null; currency: string;
};
type Item = { service_id: string; quantity: string; unit: string; unit_price_cents: number | string; original_unit_price_cents?: number | string; adjustment_reason?: string; line_total_cents: number };
type Proposal = {
  request_id: string; proposal_id: string; version: number; status: string; title: string; scope: string; exclusions: string[];
  customer_request: { customer_name: string; customer_email: string; service_address?: string; message: string };
  citations: { chunk_id: string; source: string; text: string }[];
  quote: { items: Item[]; currency: string; total_cents: number };
};
const money = (amount: number, currency: string) => new Intl.NumberFormat('en-US', {
  style: 'currency', currency,
}).format(amount / 100);
const labels: Record<string, string> = { awaiting_clarification: 'Awaiting clarification', pending_draft: 'Pending draft',
  awaiting_approval: 'Ready for review', drafting: 'Ready for review', approved: 'Approved', sent: 'Staged in local outbox' };
const statusLabel = (status: string) => labels[status] || status.replaceAll('_', ' ');

type OutboxEntry = {
  message_id: string; proposal_id: string; version: number; kind: string; recipient: string;
  created_at: string; attachment_type: string | null; title: string; customer_name: string;
};
type InboxData = { requests: Summary[]; outbox: OutboxEntry[] };
type Screen = 'dashboard' | 'requests' | 'outbox' | 'pricing' | 'integrations' | 'quote-form';
const navigation: NavigationItem<Screen>[] = [
  { key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { key: 'requests', label: 'Requests', icon: Inbox },
  { key: 'outbox', label: 'Local outbox', icon: Send },
];
const tools: NavigationItem<Screen>[] = [
  { key: 'quote-form', label: 'Quote form', icon: Link2 },
  { key: 'pricing', label: 'Pricing', icon: DollarSign },
  { key: 'integrations', label: 'Integrations', icon: Database },
];
const errorMessage = (e: unknown) => e instanceof Error ? e.message : String(e);

export default function StaffWorkspace() {
  const [key, setKey] = useState(''), [initial, setInitial] = useState<InboxData | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  async function unlock(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError('');
    try { setInitial(await api('/api/proposals', key)); }
    catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); }
  }
  if (initial) return <StaffDashboard staffKey={key} initial={initial}
    lock={() => { setKey(''); setInitial(null); setError(''); }}/>;
  return <main className="content connected">
    <PageHeader eyebrow="QUOTEAI" title="QuoteAI | Greenview staff workspace"/>
    {error && <p role="alert">{error}</p>}
    <SectionCard title="Staff sign in" icon={<LockKeyhole size={18}/>}><form onSubmit={unlock} className="connected-form">
      <Field label="Local staff review key"><input type="password" required disabled={busy} autoComplete="off" value={key} onChange={e => setKey(e.target.value)}/></Field>
      <button className="btn btn-primary" disabled={busy}>Unlock workspace</button>
    </form></SectionCard>
  </main>;
}

function StaffDashboard({ staffKey, initial, lock }: { staffKey: string; initial: InboxData; lock: () => void }) {
  const [data, setData] = useState(initial), [screen, setScreen] = useState<Screen>('dashboard');
  const [requestId, setRequestId] = useState(''), [query, setQuery] = useState('');
  const [refresh, setRefresh] = useState(0), [error, setError] = useState('');

  useEffect(() => {
    let active = true, loading = false;
    async function update() {
      if (loading || document.hidden) return;
      loading = true;
      try {
        const current = await api('/api/proposals', staffKey);
        if (active) { setData(current); setError(''); }
      } catch (e) { if (active) setError(errorMessage(e)); }
      finally { loading = false; }
    }
    void update();
    window.addEventListener('focus', update);
    const timer = window.setInterval(update, 15000);
    return () => { active = false; window.removeEventListener('focus', update); window.clearInterval(timer); };
  }, [staffKey, screen, requestId, refresh]);

  function navigate(next: Screen) {
    setScreen(next); setRequestId(''); setQuery('');
    window.scrollTo(0, 0);
  }
  function open(id: string) { setScreen('requests'); setRequestId(id); window.scrollTo(0, 0); }
  function list(rows: Summary[], empty: string) {
    return rows.length ? <div className="request-list">{rows.map(row =>
      <RequestRow key={row.request_id} name={row.customer_name} title={row.customer_name}
        detail={row.total_cents === null ? row.messages[0] : row.work.join(' · ') + ' · ' + money(row.total_cents, row.currency)}
        badge={<Badge tone={row.status === 'approved' ? 'teal' : 'neutral'}>{statusLabel(row.status)}</Badge>}
        onClick={() => open(row.request_id)}/>)}</div> : <p className="page-description">{empty}</p>;
  }

  const selected = data.requests.find(r => r.request_id === requestId);
  const pending = data.requests.filter(r => r.status === 'awaiting_approval' || r.status === 'drafting');
  const approved = data.requests.filter(r => r.status === 'approved');
  const matches = data.requests.filter(r => [r.customer_name, r.request_id, ...r.messages, ...r.work, statusLabel(r.status)].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  const reload = <button className="btn btn-secondary" onClick={() => setRefresh(n => n + 1)}><RefreshCw size={16}/> Refresh requests</button>;
  return <WorkspaceLayout screen={screen} home="dashboard" navigate={navigate} navigation={navigation} tools={tools} mobile={[...navigation, ...tools.filter(item => item.key !== 'quote-form')]}
    company="Greenview Services" subtitle="Staff workspace" search={query}
    onSearch={value => { setRequestId(''); setScreen('requests'); setQuery(value); }}
    account={<button className="btn btn-secondary" onClick={lock}><LockKeyhole size={15}/> Lock workspace</button>}>
    {error && <p role="alert">{error}</p>}
    {selected?.proposal_id ? <StaffDraft key={selected.proposal_id} id={selected.proposal_id} staffKey={staffKey} back={() => navigate('requests')}/> :
      selected ? <>
        <PageHeader eyebrow="WORKSPACE / REQUESTS" title={selected.customer_name}
          action={<button className="btn btn-secondary" onClick={() => navigate('requests')}>Back to requests</button>}/>
        <SectionCard title="Request conversation" aside={<Badge>{statusLabel(selected.status)}</Badge>}>
          {selected.messages.map((message, i) => <p key={i}>{message}</p>)}
          {selected.question && <InfoBox title="Asked by Greenview">{selected.question}</InfoBox>}
        </SectionCard>
      </> : screen === 'pricing' ? <><PageHeader eyebrow="TOOLS" title="Pricing"/><CompanyRates staffKey={staffKey}/></> :
      screen === 'integrations' ? <><PageHeader eyebrow="TOOLS" title="Connections"/><Integrations staffKey={staffKey}/></> :
      screen === 'quote-form' ? <QuoteFormSharing staffKey={staffKey}/> :
      screen === 'dashboard' ? <>
        <PageHeader eyebrow="OVERVIEW" title="QuoteAI | Greenview staff workspace" action={<div className="action-buttons">{reload}
          <button className="btn btn-primary" onClick={() => navigate('quote-form')}><Link2 size={16}/> Share quote form</button>
        </div>}/>
        <div className="stats-grid">
          <StatCard label="Customer requests" value={new Set(data.requests.map(r => r.request_id)).size} icon={Inbox}/>
          <StatCard label="Pending review" value={pending.length} icon={FileText}/>
          <StatCard label="Approved to stage" value={approved.length} icon={ShieldCheck}/>
          <StatCard label="Local outbox entries" value={data.outbox.length} icon={Send}/>
        </div>
        <div className="dashboard-grid">
          <SectionCard title="Recent requests" icon={<Inbox size={19}/>} aside={<button className="text-link" onClick={() => navigate('requests')}>View all requests <ArrowRight size={15}/></button>}>
            {list(data.requests.slice(0, 5), 'No customer requests yet.')}
          </SectionCard>
          <SectionCard title="Ready to stage" className="action-card" icon={<ShieldCheck size={19}/>}>
            <div className="action-illustration"><FileCheck2 size={42}/></div>
            {list(approved.slice(0, 3), 'No approved proposals waiting to be staged.')}
          </SectionCard>
        </div>
        <Integrations staffKey={staffKey}/>
      </> : screen === 'requests' ? <>
        <PageHeader eyebrow="WORKSPACE / REQUESTS" title="Customer requests" action={reload}/>
        <SectionCard title="Requests inbox" icon={<Inbox size={19}/>} aside={<Badge>{matches.length} shown</Badge>}>
          {list(matches, query ? 'No matching requests.' : 'No customer requests yet.')}
        </SectionCard>
      </> : <>
        <PageHeader eyebrow="WORKSPACE / DELIVERY" title="Local outbox" action={reload}/>
        <SectionCard title="Staged entries" icon={<Send size={19}/>}>
          {data.outbox.length === 0 && <p className="page-description">The local outbox is empty.</p>}
          {data.outbox.map(entry => <article className="outbox-entry" key={entry.message_id}>
            <h3>{entry.title} · Version {entry.version}</h3>
            <p>{entry.customer_name} · {entry.recipient}</p>
            <p>{entry.kind === 'followup' ? 'Follow-up' : 'Proposal'} · {new Date(entry.created_at).toLocaleString()}</p>
            {entry.kind === 'proposal' && entry.attachment_type === 'application/pdf' &&
              <StagedPdf id={entry.proposal_id} version={entry.version} staffKey={staffKey}/>}
          </article>)}
        </SectionCard>
      </>}
  </WorkspaceLayout>;
}

function StaffDraft({ id, staffKey, back }: { id: string; staffKey: string; back: () => void }) {
  const [p, setProposal] = useState<Proposal | null>(null), [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    api('/api/proposals/' + encodeURIComponent(id), staffKey)
      .then(result => { if (active) setProposal(result); })
      .catch(e => { if (active) setError(errorMessage(e)); });
    return () => { active = false; };
  }, [id, staffKey]);
  return <>
    <PageHeader eyebrow="WORKSPACE / REQUESTS" title="Proposal review"
      action={<button className="btn btn-secondary" onClick={back}>Back to requests</button>}/>
    {error ? <p role="alert">{error}</p> : p ? <DraftReview initial={p} staffKey={staffKey}/> : <p role="status">Loading proposal…</p>}
  </>;
}

function StagedPdf({ id, version, staffKey }: { id: string; version: number; staffKey: string }) {
  const [open, setOpen] = useState(false), [pdf, setPdf] = useState(''), [error, setError] = useState('');
  useEffect(() => {
    if (!open) return;
    let active = true, url = '';
    request('/api/proposals/' + encodeURIComponent(id) + '/versions/' + version + '/pdf', staffKey)
      .then(response => response.blob()).then(blob => {
        if (active) { url = URL.createObjectURL(blob); setPdf(url); }
      }).catch(e => { if (active) { setError(errorMessage(e)); setOpen(false); } });
    return () => { active = false; if (url) URL.revokeObjectURL(url); };
  }, [id, version, staffKey, open]);
  return <div className="connected-form">
    <button className="btn btn-secondary" disabled={open} onClick={() => { setError(''); setOpen(true); }}>Open staged PDF</button>
    {error && <p role="alert">{error}</p>}
    {pdf && <><iframe className="staged-pdf" title="Staged proposal PDF" src={pdf}/>
      <a href={pdf} download="proposal.pdf">Download this PDF</a></>}
  </div>;
}

function PolicyPassages({ citations }: { citations: Proposal['citations'] }) {
  return <SectionCard title="Supporting policy" icon={<BookOpen size={18}/>} className="policy-card">
    {citations.length === 0 && <p className="page-description">No policy passages saved with this version.</p>}
    {citations.map(citation => {
      const split = citation.source.indexOf(', ');
      const source = split < 0 ? citation.source : citation.source.slice(0, split);
      const title = split < 0 ? citation.source : citation.source.slice(split + 2);
      // Render the catalog annotation separately when it follows the saved passage.
      const catalog = /\s+Service ID `([^`]+)` · unit `([^`]+)`\.$/.exec(citation.text);
      const body = catalog ? citation.text.slice(0, catalog.index) : citation.text;
      const [lead, ...rules] = body.split(/(?<=[.!?])\s+(?=[A-Z])/);
      return <article className="policy-passage" key={citation.chunk_id + citation.source}>
        <div className="policy-source"><span className="policy-id">{citation.chunk_id}</span>{split >= 0 && source}</div>
        <h4>{title}</h4><p>{lead}</p>
        {rules.length > 0 && <ul>{rules.map((rule, i) => <li key={i}>{rule}</li>)}</ul>}
        {catalog && <div className="policy-catalog"><span>Service ID <code>{catalog[1]}</code></span>
          <span>Unit <code>{catalog[2]}</code></span></div>}
      </article>;
    })}
  </SectionCard>;
}

function DraftReview({ initial, staffKey }: { initial: Proposal; staffKey: string }) {
  const [p, setProposal] = useState(initial), [title, setTitle] = useState(initial.title), [scope, setScope] = useState(initial.scope);
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [editingRate, setEditingRate] = useState(false);
  const path = '/api/proposals/' + encodeURIComponent(p.proposal_id);
  const changed = title.trim() !== p.title || scope.trim() !== p.scope;
  const staged = p.status === 'sent', reviewed = staged || p.status === 'approved';
  async function act(action: 'edit' | 'approve' | 'send') {
    setBusy(true); setError('');
    try {
      const result = await api(path + '/' + action, staffKey, {
        version: p.version, ...(action === 'edit' ? { title, scope } : {}),
      });
      setProposal(result.proposal); setTitle(result.proposal.title); setScope(result.proposal.scope);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  return <div className="proposal-review">
    {error && <p role="alert">{error}</p>}
    <div className="builder-grid review-grid">
      <section className="card quote-summary" aria-labelledby="review-title">
        <header className="review-band">
          <span className="review-version"><FileText size={15}/> Version {p.version}</span>
          <Badge tone={reviewed ? 'teal' : 'amber'}>{statusLabel(p.status)}</Badge>
          <h2 id="review-title">{p.title}</h2>
        </header>
        <div className="review-content">
          <dl className="review-contact">
            <div><dt>Prepared for</dt><dd><strong>{p.customer_request.customer_name}</strong>
              <span>{p.customer_request.customer_email}</span></dd></div>
            {p.customer_request.service_address && <div><dt>Service address</dt><dd>{p.customer_request.service_address}</dd></div>}
          </dl>
          <h3>Scope of work</h3><p className="review-scope">{p.scope}</p>
          {p.exclusions.length > 0 && <><h3>Exclusions</h3><ul>{p.exclusions.map((line, i) => <li key={i}>{line}</li>)}</ul></>}
          <div className="review-table-wrap"><table className="connected-items" aria-label="Proposal pricing">
            <thead><tr><th>Service</th><th>Quantity</th><th>Unit price</th><th>Amount</th></tr></thead>
            <tbody>{p.quote.items.map((item, i) => <tr key={i}><td>{serviceName(item.service_id)}</td><td>{item.quantity} {unitName(item.unit)}</td>
              <td>{rateLabel(item.unit_price_cents)}{item.original_unit_price_cents != null &&
                <small className="rate-note">Original {rateLabel(item.original_unit_price_cents)} · {item.adjustment_reason}</small>}</td>
              <td>{money(item.line_total_cents, p.quote.currency)}</td></tr>)}</tbody>
          </table></div>
          <div className="total-row"><span>{p.quote.items.every(item => item.service_id === 'lawn_mowing') ? 'Estimated total per visit' : 'Estimated total'}</span>
            <strong>{money(p.quote.total_cents, p.quote.currency)}</strong></div>
          <details className="review-disclosure"><summary>Original request</summary><p className="request-message">{p.customer_request.message}</p></details>
          <details className="review-disclosure"><summary>Record details</summary>
            <dl className="review-ids"><div><dt>Request ID</dt><dd>{p.request_id}</dd></div>
              <div><dt>Proposal ID</dt><dd>{p.proposal_id}</dd></div></dl>
          </details>
        </div>
      </section>
      <PolicyPassages citations={p.citations}/>
    </div>
    {!staged && <SectionCard title="One-time price adjustment" icon={<SlidersHorizontal size={18}/>}>
      {editingRate ? <Adjustment p={p} path={path} staffKey={staffKey} cancel={() => setEditingRate(false)}
        saved={next => { setProposal(next); setEditingRate(false); }}/> :
        <button className="btn btn-secondary" disabled={busy || changed} onClick={() => setEditingRate(true)}>Adjust draft price</button>}
    </SectionCard>}
    <SectionCard title="Review proposal" icon={<ClipboardList size={18}/>}><div className="connected-form">
      <Field label="Proposal title"><input disabled={editingRate} value={title} maxLength={2500} onChange={e => setTitle(e.target.value)}/></Field>
      <Field label="Scope of work"><textarea disabled={editingRate} value={scope} rows={3} maxLength={2500} onChange={e => setScope(e.target.value)}/></Field>
      <div className="action-buttons">
        <button className="btn btn-secondary" disabled={busy || editingRate || !changed || !title.trim() || !scope.trim()} onClick={() => act('edit')}>Save new version</button>
        <button className="btn btn-secondary" disabled={busy || editingRate || changed || reviewed} onClick={() => act('approve')}>Approve version {p.version}</button>
        <button className="btn btn-primary" disabled={busy || editingRate || changed || !reviewed} onClick={() => act('send')}>{staged ? 'Retry staging' : 'Stage in local outbox'}</button>
      </div>
      {staged && <><div role="status"><InfoBox title="PDF staged in local outbox" tone="teal">Version {p.version} · {p.customer_request.customer_email}</InfoBox></div>
        <StagedPdf key={p.version} id={p.proposal_id} version={p.version} staffKey={staffKey}/></>}
    </div></SectionCard>
  </div>;
}

function Adjustment({ p, path, staffKey, saved, cancel }: {
  p: Proposal; path: string; staffKey: string; saved: (next: Proposal) => void; cancel: () => void;
}) {
  const [index, setIndex] = useState(0), [rate, setRate] = useState(''), [reason, setReason] = useState('');
  const [preview, setPreview] = useState<Proposal['quote'] | null>(null), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const item = p.quote.items[index];
  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const result = await api(path + (preview ? '/adjust' : '/preview-adjustment'), staffKey,
        { index, unit_rate: rate, reason, version: p.version });
      if (preview) saved(result.proposal);
      else setPreview(result.quote);
    } catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); }
  }
  return <form className="connected-form" onSubmit={submit}>
    <Field label="Service line"><select disabled={busy} value={index} onChange={e => { setIndex(Number(e.target.value)); setPreview(null); }}>
      {p.quote.items.map((line, i) => <option key={i} value={i}>{serviceName(line.service_id)} · {line.quantity} {unitName(line.unit)}</option>)}
    </select></Field>
    <p>Saved rate {rateLabel(item.unit_price_cents)} per {unitName(item.unit)}</p>
    <Field label="Adjusted unit rate (USD)"><input disabled={busy} required inputMode="decimal" maxLength={16} value={rate}
      onChange={e => { setRate(e.target.value); setPreview(null); }}/></Field>
    <Field label="Reason for adjustment"><input disabled={busy} required maxLength={250} value={reason}
      onChange={e => { setReason(e.target.value); setPreview(null); }}/></Field>
    {preview && <InfoBox title="Adjustment preview">
      {rateLabel(item.unit_price_cents)} → {rateLabel(preview.items[index].unit_price_cents)} per {unitName(item.unit)}.
      {' Revised total '}{money(preview.total_cents, preview.currency)}. The new version requires approval.
    </InfoBox>}
    {error && <p role="alert">{error}</p>}
    <div className="action-buttons"><button className="btn btn-primary" disabled={busy}>
      {preview ? 'Save adjusted version' : 'Preview adjustment'}</button>
      <button type="button" className="btn btn-secondary" disabled={busy} onClick={cancel}>Cancel</button></div>
  </form>;
}
