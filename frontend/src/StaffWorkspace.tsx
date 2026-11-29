import { useEffect, useState, type FormEvent } from 'react';
import { ArrowRight, FileCheck2, FileText, Inbox, LayoutDashboard, LockKeyhole, RefreshCw, Send, ShieldCheck } from 'lucide-react';
import { PageHeader, RequestRow, StatCard, WorkspaceLayout, type NavigationItem } from './WorkspaceLayout';
import { Badge, Field, InfoBox, SectionCard } from './components';
import { api, request } from './connectedApi';

type Summary = {
  proposal_id: string; request_id: string; customer_name: string; status: string; work: string[];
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

type OutboxEntry = {
  message_id: string; proposal_id: string; version: number; kind: string; recipient: string;
  created_at: string; attachment_type: string | null; title: string; customer_name: string;
};
type InboxData = { requests: Summary[]; outbox: OutboxEntry[] };
type Screen = 'dashboard' | 'requests' | 'outbox';
const navigation: NavigationItem<Screen>[] = [
  { key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { key: 'requests', label: 'Requests', icon: Inbox },
  { key: 'outbox', label: 'Local outbox', icon: Send },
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
  const [draftId, setDraftId] = useState(''), [query, setQuery] = useState('');
  const [refresh, setRefresh] = useState(0), [error, setError] = useState('');

  useEffect(() => {
    if (draftId) return;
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
  }, [staffKey, screen, draftId, refresh]);

  function navigate(next: Screen) {
    setScreen(next); setDraftId(''); setQuery('');
    window.scrollTo(0, 0);
  }
  function open(id: string) { setScreen('requests'); setDraftId(id); window.scrollTo(0, 0); }
  function list(rows: Summary[], empty: string) {
    return rows.length ? <div className="request-list">{rows.map(row =>
      <RequestRow key={row.proposal_id} name={row.customer_name} title={row.customer_name}
        detail={row.work.join(' · ') + ' · ' + money(row.total_cents, row.currency)}
        badge={<Badge tone={row.status === 'approved' ? 'teal' : 'neutral'}>{statusLabel(row.status)}</Badge>}
        onClick={() => open(row.proposal_id)}/>)}</div> : <p className="page-description">{empty}</p>;
  }

  const pending = data.requests.filter(r => r.status === 'awaiting_approval' || r.status === 'drafting');
  const approved = data.requests.filter(r => r.status === 'approved');
  const matches = data.requests.filter(r => [r.customer_name, ...r.work].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  const reload = <button className="btn btn-secondary" onClick={() => setRefresh(n => n + 1)}><RefreshCw size={16}/> Refresh requests</button>;
  return <WorkspaceLayout screen={screen} home="dashboard" navigate={navigate} navigation={navigation} mobile={navigation}
    company="Greenview Services" subtitle="Staff workspace" search={query}
    onSearch={value => { setDraftId(''); setScreen('requests'); setQuery(value); }}
    account={<button className="btn btn-secondary" onClick={lock}><LockKeyhole size={15}/> Lock workspace</button>}>
    {error && <p role="alert">{error}</p>}
    {draftId ? <StaffDraft key={draftId} id={draftId} staffKey={staffKey} back={() => navigate('requests')}/> :
      screen === 'dashboard' ? <>
        <PageHeader eyebrow="OVERVIEW" title="QuoteAI | Greenview staff workspace" action={reload}/>
        <div className="stats-grid">
          <StatCard label="Customer requests" value={new Set(data.requests.map(r => r.request_id)).size} icon={Inbox}/>
          <StatCard label="Pending review" value={pending.length} icon={FileText}/>
          <StatCard label="Approved to stage" value={approved.length} icon={ShieldCheck}/>
          <StatCard label="Local outbox entries" value={data.outbox.length} icon={Send}/>
        </div>
        <div className="dashboard-grid">
          <SectionCard title="Pending drafts" icon={<Inbox size={19}/>} aside={<button className="text-link" onClick={() => navigate('requests')}>View all requests <ArrowRight size={15}/></button>}>
            {list(pending.slice(0, 5), 'No drafts awaiting review.')}
          </SectionCard>
          <SectionCard title="Ready to stage" className="action-card" icon={<ShieldCheck size={19}/>}>
            <div className="action-illustration"><FileCheck2 size={42}/></div>
            {list(approved.slice(0, 3), 'No approved proposals waiting to be staged.')}
          </SectionCard>
        </div>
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

function DraftReview({ initial, staffKey }: { initial: Proposal; staffKey: string }) {
  const [p, setProposal] = useState(initial), [title, setTitle] = useState(initial.title), [scope, setScope] = useState(initial.scope);
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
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
  return <>
    {error && <p role="alert">{error}</p>}
    <div className="builder-grid staff-detail">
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
    </div>
    <SectionCard title="Review proposal"><div className="connected-form">
      <Field label="Proposal title"><input value={title} maxLength={2500} onChange={e => setTitle(e.target.value)}/></Field>
      <Field label="Scope of work"><textarea value={scope} rows={3} maxLength={2500} onChange={e => setScope(e.target.value)}/></Field>
      <div className="action-buttons">
        <button className="btn btn-secondary" disabled={busy || !changed || !title.trim() || !scope.trim()} onClick={() => act('edit')}>Save new version</button>
        <button className="btn btn-secondary" disabled={busy || changed || reviewed} onClick={() => act('approve')}>Approve version {p.version}</button>
        <button className="btn btn-primary" disabled={busy || changed || !reviewed} onClick={() => act('send')}>{staged ? 'Retry staging' : 'Stage in local outbox'}</button>
      </div>
      {staged && <><div role="status"><InfoBox title="PDF staged in local outbox" tone="teal">Version {p.version} · {p.customer_request.customer_email}</InfoBox></div>
        <StagedPdf key={p.version} id={p.proposal_id} version={p.version} staffKey={staffKey}/></>}
    </div></SectionCard>
  </>;
}
