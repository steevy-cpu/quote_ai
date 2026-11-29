import { useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  ArrowLeft, ArrowRight, Bell, Building2, CalendarClock, Check,
  CheckCircle2, ChevronRight, ClipboardList, Clock3, Database, Download, Eye,
  FileCheck2, FilePlus2, FileText, Inbox, LayoutDashboard, Mail, Menu,
  Plus, Save, Search, Send, Settings2, ShieldCheck,
  Sparkles, Trash2, X,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { Badge, EmptyState, Field, InfoBox, SectionCard } from './components';
import { DEMO_REQUESTS, EMPTY_QUOTE, INITIAL_WORKSPACE, MONEY, SAMPLE_RATES, SUM, formErrors } from './demoData';
import type { CustomerRequest, Quote, QuoteLineItem, Screen, WorkspaceData } from './types';

const STORE_KEY = 'quoteai-local-demo-v1';

type NavigationItem = { key: Screen; label: string; icon: LucideIcon };
const WORKSPACE_NAV: NavigationItem[] = [
  { key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { key: 'requests', label: 'Requests', icon: Inbox },
  { key: 'builder', label: 'Create proposal', icon: FilePlus2 },
  { key: 'editor', label: 'Proposal editor', icon: FileText },
  { key: 'preview', label: 'PDF preview', icon: Eye },
  { key: 'followups', label: 'Follow-ups', icon: CalendarClock },
];

function loadData(): WorkspaceData {
  try {
    const saved = window.localStorage.getItem(STORE_KEY);
    if (saved) {
      const parsed = JSON.parse(saved) as WorkspaceData;
      if (parsed && parsed.quote && parsed.company && Array.isArray(parsed.quote.items)) return parsed;
    }
  } catch { /* Private browsing / invalid demo data: use defaults. */ }
  return INITIAL_WORKSPACE;
}

function PageHeader({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: ReactNode }) {
  return <header className="page-header"><div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><p className="page-description">{description}</p></div>{action && <div className="page-actions">{action}</div>}</header>;
}

function PrimaryButton({ children, onClick, disabled = false, kind = 'primary', className = '', type = 'button' }: { children: ReactNode; onClick?: () => void; disabled?: boolean; kind?: 'primary' | 'secondary' | 'ghost'; className?: string; type?: 'button' | 'submit' }) {
  return <button className={`btn btn-${kind} ${className}`} type={type} onClick={onClick} disabled={disabled}>{children}</button>;
}

function Steps({ active }: { active: number }) {
  const steps = ['Request details', 'Company pricing', 'Review proposal'];
  return <div className="steps" aria-label="Quote creation progress">
    {steps.map((step, index) => <div key={step} className={`step ${index === active ? 'step-current' : ''} ${index < active ? 'step-done' : ''}`}>
      <span className="step-num">{index < active ? <Check size={12}/> : index + 1}</span><span>{step}</span>
      {index < steps.length - 1 && <i/>}
    </div>)}
  </div>;
}

export default function App() {
  const [screen, setScreen] = useState<Screen>('dashboard');
  const [workspace, setWorkspace] = useState<WorkspaceData>(loadData);
  const [search, setSearch] = useState('');
  const [toast, setToast] = useState('');
  const [formNotice, setFormNotice] = useState('');
  const [menuOpen, setMenuOpen] = useState(false);

  const quote = workspace.quote;
  const company = workspace.company;
  const total = SUM(quote);
  const errors = formErrors(quote);
  const matches = useMemo(() => DEMO_REQUESTS.filter(request =>
    [request.customerName, request.subject, request.service, request.id].some(value => value.toLowerCase().includes(search.toLowerCase()))
  ), [search]);

  useEffect(() => {
    try { window.localStorage.setItem(STORE_KEY, JSON.stringify(workspace)); } catch { /* Storage may be disabled. */ }
  }, [workspace]);

  function navigate(to: Screen) {
    setScreen(to);
    setMenuOpen(false);
    setFormNotice('');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function notify(message: string) { setToast(message); }

  function updateQuote(patch: Partial<Quote>, invalidateApproval = true) {
    setWorkspace(previous => ({
      ...previous,
      quote: {
        ...previous.quote, ...patch,
        ...(invalidateApproval ? { approved: false, reviewed: false } : {}),
        lastSaved: new Date().toISOString(),
      },
    }));
    setFormNotice('');
  }

  function startNew() {
    setWorkspace(previous => ({ ...previous, quote: { ...EMPTY_QUOTE, lastSaved: new Date().toISOString() } }));
    setToast('A new local draft has been created.');
    navigate('builder');
  }

  function fromRequest(request: CustomerRequest) {
    setWorkspace(previous => ({
      ...previous,
      quote: {
        ...EMPTY_QUOTE,
        requestId: request.id,
        customerName: request.customerName,
        customerEmail: request.customerEmail,
        propertySize: request.propertySize,
        service: request.service,
        lastSaved: new Date().toISOString(),
      },
    }));
    notify(`Created a draft from ${request.id}. Add the exact work scope.`);
    navigate('builder');
  }

  function generateSampleDraft() {
    if (errors.length > 0) {
      setFormNotice(errors.join(' '));
      return;
    }
    const rate = SAMPLE_RATES[quote.service];
    if (!rate) { setFormNotice('No sample rate is configured for this service.'); return; }
    const item: QuoteLineItem = {
      id: `line-${Date.now()}`,
      description: `${rate.label} — ${quote.scope.trim()}`,
      quantity: Number(quote.propertySize),
      unit: rate.unit,
      unitPrice: rate.unitPrice,
      source: 'sample-catalog',
    };
    updateQuote({ items: [item] });
    notify('Sample proposal created. Review every line and price.');
    navigate('editor');
  }

  function updateItem(id: string, patch: Partial<QuoteLineItem>) {
    updateQuote({ items: quote.items.map(item => item.id === id ? {
      ...item, ...patch,
      source: ('unitPrice' in patch || 'description' in patch) ? 'manual' : item.source,
    } : item) });
  }

  function addItem() {
    updateQuote({ items: [...quote.items, { id: `line-${Date.now()}`, description: '', quantity: 1, unit: 'item', unitPrice: 0, source: 'manual' }] });
  }

  function removeItem(id: string) { updateQuote({ items: quote.items.filter(item => item.id !== id) }); }

  function approveQuote() {
    const badLine = quote.items.some(item => !item.description.trim() || !Number.isFinite(item.quantity) || item.quantity <= 0 || !Number.isFinite(item.unitPrice) || item.unitPrice < 0);
    if (formErrors(quote).length || quote.items.length === 0 || badLine) {
      setFormNotice('Correct the customer details, scope and all line items before approval.');
      return;
    }
    if (!quote.reviewed) { setFormNotice('Confirm that you reviewed the scope and every displayed rate.'); return; }
    updateQuote({ approved: true, reviewed: true }, false);
    notify('Proposal approved locally. Email sending is not connected.');
    navigate('preview');
  }

  const navButton = (item: NavigationItem, mobile = false) => {
    const Icon = item.icon;
    return <button key={item.key} className={`${mobile ? 'mobile-link' : 'nav-link'} ${screen === item.key ? 'active' : ''}`} onClick={() => navigate(item.key)} aria-current={screen === item.key ? 'page' : undefined}>
      <Icon size={mobile ? 19 : 18}/><span>{mobile && item.key === 'builder' ? 'New quote' : item.label}</span>
    </button>;
  };

  return <div className="app-shell">
    <aside className={`sidebar ${menuOpen ? 'sidebar-open' : ''}`}>
      <button className="brand" onClick={() => navigate('dashboard')}><span className="brand-icon"><Sparkles size={18}/></span><span>quote<span className="brand-highlight">ai</span></span></button>
      <div className="nav-caption">WORKSPACE</div>
      <nav aria-label="Workspace navigation" className="sidebar-nav">{WORKSPACE_NAV.map(item => navButton(item))}</nav>
      <div className="sidebar-divider"/>
      <div className="nav-caption">TOOLS</div>
      <nav aria-label="Tools"><button className={`nav-link ${screen === 'settings' ? 'active' : ''}`} onClick={() => navigate('settings')}><Settings2 size={18}/> Settings</button></nav>
      <div className="sidebar-bottom"><div className="workspace-avatar">G</div><div><strong>{company.name}</strong><small>Local demo workspace</small></div><ChevronRight size={16}/></div>
    </aside>

    <div className="main-area">
      <div className="topbar">
        <button className="menu-toggle" onClick={() => setMenuOpen(!menuOpen)} aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}>{menuOpen ? <X size={20}/> : <Menu size={20}/>}</button>
        <div className="topbar-search"><Search size={18}/><input aria-label="Search customer requests" placeholder="Search requests, customers..." value={search} onChange={event => { setSearch(event.target.value); navigate('requests'); }}/></div>
        <div className="topbar-right"><Badge tone="teal"><span className="small-dot"/> Demo workspace</Badge><button className="icon-button" title="No real notifications connected" aria-label="Notifications not connected"><Bell size={18}/></button><button className="top-account" onClick={() => navigate('settings')}><span>OC</span><b>My workspace</b></button></div>
      </div>

      <main className="content">
        {screen === 'dashboard' && <>
          <PageHeader eyebrow="OVERVIEW" title="Good morning, welcome to QuoteAI" description="A clearer way to turn customer requests into client-ready proposals." action={<PrimaryButton onClick={startNew}><Plus size={17}/> New proposal</PrimaryButton>}/>
          <InfoBox title="Local demonstration" tone="blue">All customers, requests and rates displayed here are examples. No inbox, AI model, pricing database or email sender is connected.</InfoBox>
          <div className="stats-grid">
            {[
              { label: 'Sample requests', value: DEMO_REQUESTS.length, icon: Inbox, hint: 'Inbox demo data' },
              { label: 'Current draft', value: quote.items.length ? '1' : '0', icon: FileText, hint: quote.items.length ? 'Awaiting your review' : 'Create your first quote' },
              { label: 'Approved locally', value: quote.approved ? '1' : '0', icon: ShieldCheck, hint: 'Not sent to any customer' },
              { label: 'Follow-ups scheduled', value: '0', icon: CalendarClock, hint: 'Backend connection required' },
            ].map(stat => <SectionCard key={stat.label} className="stat-card"><div className="stat-top"><span>{stat.label}</span><stat.icon size={19}/></div><div className="stat-value">{stat.value}</div><p>{stat.hint}</p></SectionCard>)}
          </div>
          <div className="dashboard-grid">
            <SectionCard title="Recent customer requests" icon={<Inbox size={19}/>} aside={<button className="text-link" onClick={() => navigate('requests')}>View all <ArrowRight size={15}/></button>}>
              <div className="request-list">{DEMO_REQUESTS.map(request => <button className="request-row" key={request.id} onClick={() => fromRequest(request)}><div className="request-initial">{request.customerName.split(' ').map(p => p[0]).join('')}</div><div className="request-copy"><strong>{request.subject}</strong><small>{request.customerName} · {request.received}</small></div><Badge tone={request.status === 'New' ? 'blue' : 'neutral'}>{request.status}</Badge><ChevronRight className="request-chevron" size={18}/></button>)}</div>
            </SectionCard>
            <SectionCard className="action-card" title="Your proposal workspace" icon={<Sparkles size={19}/>}><div className="action-illustration"><FileCheck2 size={42}/><span className="action-sparkle"><Sparkles size={16}/></span></div><h3>From request to polished PDF</h3><p>Capture project details, check sample prices, edit the quote and print a PDF preview.</p><PrimaryButton onClick={quote.items.length ? () => navigate('editor') : startNew}>{quote.items.length ? 'Continue current draft' : 'Create a proposal'} <ArrowRight size={17}/></PrimaryButton></SectionCard>
          </div>
        </>}

        {screen === 'requests' && <>
          <PageHeader eyebrow="WORKSPACE / INBOX" title="Customer requests" description="Review incoming messages and turn them into a structured proposal." action={<PrimaryButton onClick={startNew}><Plus size={17}/> Manual request</PrimaryButton>}/>
          <InfoBox title="Sample inbox" tone="blue">Email reading and MCP synchronization will be connected by the backend team. These three messages are example data.</InfoBox>
          <SectionCard title="Requests inbox" icon={<Inbox size={19}/>} aside={<Badge tone="neutral">{matches.length} shown</Badge>}>
            {matches.length ? <div className="request-list">{matches.map(request => <div key={request.id} className="inbox-row"><div className="request-initial">{request.customerName.split(' ').map(p => p[0]).join('')}</div><div className="inbox-main"><div className="inbox-first"><strong>{request.customerName}</strong><span>{request.received}</span></div><h3>{request.subject}</h3><p>{request.body}</p><div className="inbox-bottom"><Badge tone="neutral">{request.service}</Badge><span>{request.propertySize} sq. ft.</span></div></div><PrimaryButton kind="secondary" onClick={() => fromRequest(request)}>Create quote <ArrowRight size={16}/></PrimaryButton></div>)}</div> : <EmptyState title="No matching requests" description="Try another customer name or service." action={<PrimaryButton kind="secondary" onClick={() => setSearch('')}>Clear search</PrimaryButton>}/>}
          </SectionCard>
        </>}

        {screen === 'builder' && <>
          <PageHeader eyebrow="PROPOSALS / NEW" title="Create a proposal" description="Provide the project details. Confirm the work scope before creating the sample draft." action={<Badge tone="amber">Draft · autosaved locally</Badge>}/>
          <Steps active={0}/>
          {quote.requestId && <div className="import-banner"><Mail size={20}/><div><b>Imported request · {quote.requestId}</b><p>Customer details filled from the example inbox. Review the scope before pricing.</p></div><Badge tone="teal">From inbox</Badge></div>}
          <div className="builder-grid">
            <SectionCard title="Customer & project details" className="form-card"><p className="card-subtitle">These details will appear in the proposal.</p><div className="field-grid">
              <Field label="Customer name" required><input value={quote.customerName} onChange={e => updateQuote({ customerName: e.target.value })} placeholder="e.g., Emily Carter" autoComplete="name"/></Field>
              <Field label="Customer email" required><input type="email" value={quote.customerEmail} onChange={e => updateQuote({ customerEmail: e.target.value })} placeholder="name@example.com" autoComplete="email"/></Field>
              <Field label="Service type" required><select value={quote.service} onChange={e => updateQuote({ service: e.target.value, items: [] })}><option value="Landscaping">Landscaping</option><option value="Painting">Painting</option><option value="Cleaning">Cleaning</option></select></Field>
              <Field label="Property area (sq. ft.)" required><input inputMode="decimal" type="number" min="1" step="1" value={quote.propertySize} onChange={e => updateQuote({ propertySize: e.target.value })} placeholder="e.g., 2500"/></Field>
              <div className="full-span"><Field label="Specific work scope" required hint="Be precise. An area measurement alone cannot define a complete landscaping or service quote."><textarea rows={5} value={quote.scope} onChange={e => updateQuote({ scope: e.target.value })} placeholder="Example: One-time lawn mowing, edging, clipping removal, and cleanup. Site accessible from driveway."/></Field></div>
            </div></SectionCard>
            <SectionCard title="Company knowledge" icon={<Database size={18}/>} className="knowledge-card"><p className="card-subtitle">Sources that the future AI agent will use.</p><div className="source-list">
              <div className="source-row"><div className="source-icon"><ShieldCheck size={19}/></div><div><strong>Services catalog</strong><small>Sample services available</small></div><Badge tone="blue">Demo</Badge></div>
              <div className="source-row"><div className="source-icon"><Database size={19}/></div><div><strong>Pricing database</strong><small>Illustrative rates only</small></div><Badge tone="blue">Demo</Badge></div>
              <div className="source-row"><div className="source-icon"><FileText size={19}/></div><div><strong>Previous proposals</strong><small>Not connected</small></div><Badge tone="neutral">Pending</Badge></div>
            </div><div className="knowledge-spacer"/><InfoBox title={quote.scope.trim() ? 'Scope entered' : 'Missing: work scope'} tone={quote.scope.trim() ? 'teal' : 'amber'}>{quote.scope.trim() ? 'Check that every task and exclusion is described.' : 'Ask what landscaping or service work is required before calculating a quote.'}</InfoBox></SectionCard>
          </div>
          {formNotice && <div role="alert" className="validation-banner">{formNotice}</div>}
          <div className="sticky-actions"><div className="sticky-note"><ShieldCheck size={20}/><span><b>Sample data only</b><small>Rates are not company-verified. Human review is required.</small></span></div><div className="action-buttons"><PrimaryButton kind="secondary" onClick={() => notify('Draft saved to this browser.') }><Save size={17}/> Save draft</PrimaryButton><PrimaryButton onClick={generateSampleDraft}><Sparkles size={17}/> Generate sample draft</PrimaryButton></div></div>
        </>}

        {screen === 'editor' && <>
          <PageHeader eyebrow="PROPOSALS / REVIEW" title="Review proposal" description="Edit line items, review the sample pricing and explicitly approve the final contents." action={<Badge tone={quote.approved ? 'teal' : 'amber'}>{quote.approved ? 'Approved locally' : 'Needs review'}</Badge>}/>
          <Steps active={2}/>
          {!quote.items.length ? <SectionCard><EmptyState title="No line items yet" description="Create a sample quote first, then return here to edit its items." action={<PrimaryButton onClick={() => navigate('builder')}><ArrowLeft size={16}/> Open quote builder</PrimaryButton>}/></SectionCard> : <>
            <div className="editor-grid"><SectionCard title="Quote line items" icon={<ClipboardList size={19}/>} aside={<PrimaryButton kind="secondary" onClick={addItem}><Plus size={16}/> Add item</PrimaryButton>}>
              <div className="lineitems-table"><div className="lineitems-heading"><span>Description</span><span>Qty</span><span>Unit price</span><span>Amount</span><span/></div>
                {quote.items.map(item => <div key={item.id} className="lineitem-row"><div className="lineitem-desc"><input aria-label="Line item description" value={item.description} onChange={e => updateItem(item.id, { description: e.target.value })} placeholder="Describe service"/><small>{item.source === 'sample-catalog' ? 'Synthetic demo catalog rate' : 'Manually entered or edited price'} · {item.unit}</small></div><input aria-label="Quantity" type="number" min="0.01" step="any" value={item.quantity} onChange={e => updateItem(item.id, { quantity: Number(e.target.value) })}/><input aria-label="Unit price" type="number" min="0" step="0.01" value={item.unitPrice} onChange={e => updateItem(item.id, { unitPrice: Number(e.target.value) })}/><strong>{MONEY(item.quantity * item.unitPrice)}</strong><button className="icon-button danger" aria-label="Remove line item" onClick={() => removeItem(item.id)}><Trash2 size={17}/></button></div>)}
              </div><div className="total-row"><span>Estimated total</span><strong>{MONEY(total)}</strong></div>
              <Field label="Proposal notes / terms"><textarea rows={4} value={quote.notes} onChange={e => updateQuote({ notes: e.target.value })}/></Field>
            </SectionCard>
            <div className="editor-side"><SectionCard title="Verification checklist" icon={<ShieldCheck size={19}/>}><div className="checklist"><div><CheckCircle2 size={18}/><span>Customer details captured</span></div><div><CheckCircle2 size={18}/><span>Scope entered</span></div><div className="pending"><Clock3 size={18}/><span>Real company pricing unavailable</span></div><div className="pending"><Clock3 size={18}/><span>Human approval required</span></div></div><InfoBox title="No live price verification" tone="amber">This local demo uses synthetic prices. A pricing source and audit trail must be provided by the knowledge/backend team before production use.</InfoBox></SectionCard>
              <SectionCard title="Review & approval" icon={<FileCheck2 size={19}/>}><label className="approval-check"><input type="checkbox" checked={quote.reviewed} onChange={e => updateQuote({ reviewed: e.target.checked, approved: false }, false)}/><span>I personally reviewed the scope, quantities, prices and proposal notes.</span></label><PrimaryButton className="full-button" disabled={!quote.reviewed || !quote.items.length} onClick={approveQuote}><Check size={17}/> Approve local preview</PrimaryButton></SectionCard></div>
            </div>
            {formNotice && <div role="alert" className="validation-banner">{formNotice}</div>}
            <div className="sticky-actions"><div className="sticky-note"><FileText size={20}/><span><b>Changes save automatically</b><small>Editing a line item cancels the previous approval.</small></span></div><div className="action-buttons"><PrimaryButton kind="secondary" onClick={() => navigate('builder')}><ArrowLeft size={16}/> Back to details</PrimaryButton><PrimaryButton onClick={() => navigate('preview')}><Eye size={16}/> Preview proposal</PrimaryButton></div></div>
          </>}
        </>}

        {screen === 'preview' && <>
          <PageHeader eyebrow="PROPOSALS / PDF" title="Proposal preview" description="Review the document before exporting. Your browser can save this print layout as a PDF." action={<Badge tone={quote.approved ? 'teal' : 'amber'}>{quote.approved ? 'Approved locally' : 'Draft — not approved'}</Badge>}/>
          <div className="preview-layout"><div className="preview-toolbar"><div className="preview-status"><FileText size={20}/><span><b>PDF document</b><small>US Letter · Printable draft</small></span></div><div className="action-buttons"><PrimaryButton kind="secondary" onClick={() => navigate('editor')}><ArrowLeft size={16}/> Edit</PrimaryButton><PrimaryButton disabled={!quote.items.length} onClick={() => window.print()}><Download size={17}/> Print / Save PDF</PrimaryButton></div></div>
          {quote.items.length === 0 && <InfoBox title="This proposal is empty" tone="amber">Use the builder to create at least one line item before printing.</InfoBox>}
          <div className="print-root"><div className="pdf-sheet"><div className="pdf-top"><div className="pdf-company"><span className="pdf-logo"><Sparkles size={22}/></span><div><h2>{company.name}</h2><small>Professional services</small></div></div><span className="pdf-tag">PROPOSAL · DEMO</span></div><div className="pdf-heading"><p>PROJECT PROPOSAL</p><h1>{quote.service || 'Service'} estimate</h1><span>QuoteAI preview · Not a sent invoice or accepted contract</span></div><div className="pdf-details"><div><small>PREPARED FOR</small><strong>{quote.customerName || 'Customer name'}</strong><span>{quote.customerEmail || 'Customer email'}</span></div><div><small>PREPARED BY</small><strong>{company.name}</strong><span>{company.email}</span><span>{company.phone}</span></div></div><div className="pdf-scope"><h3>Project overview</h3><p>{quote.scope || 'No scope has been entered yet.'}</p></div><h3 className="pdf-items-title">Proposed services</h3><div className="pdf-table"><div className="pdf-th"><span>Service</span><span>Qty</span><span>Rate</span><span>Total</span></div>{quote.items.map(item => <div className="pdf-tr" key={item.id}><span>{item.description || 'Service item'}<small>{item.unit} · {item.source === 'sample-catalog' ? 'demo catalog' : 'manual rate'}</small></span><span>{item.quantity}</span><span>{MONEY(item.unitPrice)}</span><span>{MONEY(item.quantity * item.unitPrice)}</span></div>)}</div><div className="pdf-grand-total"><span>Estimated total</span><strong>{MONEY(total)}</strong></div><div className="pdf-terms"><h3>Notes & conditions</h3><p>{quote.notes}</p></div><div className="pdf-footer"><span>{company.address}</span><span>QuoteAI local demonstration · Sample pricing · Not verified</span></div></div></div>
          <SectionCard title="Delivery and follow-up" icon={<Mail size={19}/>} className="delivery-card"><div className="delivery-grid"><Field label="Customer email"><input value={quote.customerEmail} readOnly/></Field><Field label="Automatic follow-up"><input value="3 days after sending (not connected)" readOnly/></Field></div><InfoBox title="Sending is not yet connected" tone="amber">This frontend cannot email proposals or schedule reminders. Jorge and Vanessa's APIs are needed. No customer will receive an email from this demo.</InfoBox><div className="delivery-actions"><PrimaryButton disabled><Send size={17}/> Send to customer (coming later)</PrimaryButton></div></SectionCard>
          </div>
        </>}

        {screen === 'followups' && <>
          <PageHeader eyebrow="WORKSPACE / AUTOMATION" title="Follow-ups" description="Manage reminders after a proposal has been sent to a customer."/>
          <div className="followups-grid"><SectionCard className="followup-stat"><span className="stat-icon"><CalendarClock size={24}/></span><div><strong>0</strong><span>Scheduled follow-ups</span></div></SectionCard><SectionCard className="followup-stat"><span className="stat-icon"><Mail size={24}/></span><div><strong>0</strong><span>Emails sent through QuoteAI</span></div></SectionCard></div>
          <SectionCard title="Follow-up queue" icon={<CalendarClock size={19}/>}><EmptyState title="No follow-ups scheduled" description="Once the backend connects real proposal sending, approved quotes can be scheduled for follow-up after three days."/></SectionCard>
          <InfoBox title="Planned automation rule" tone="blue">Send a reminder three days after delivery, only if no reply has been received. The backend must allow canceling or pausing the reminder.</InfoBox>
        </>}

        {screen === 'settings' && <>
          <PageHeader eyebrow="WORKSPACE / CONFIGURATION" title="Company settings" description="Manage the details shown in your printable proposal."/>
          <div className="settings-grid"><SectionCard title="Company profile" icon={<Building2 size={19}/>}><div className="settings-fields">
            <Field label="Company name"><input value={company.name} onChange={e => setWorkspace(previous => ({ ...previous, company: { ...previous.company, name: e.target.value } }))}/></Field>
            <Field label="Contact email"><input type="email" value={company.email} onChange={e => setWorkspace(previous => ({ ...previous, company: { ...previous.company, email: e.target.value } }))}/></Field>
            <Field label="Phone"><input value={company.phone} onChange={e => setWorkspace(previous => ({ ...previous, company: { ...previous.company, phone: e.target.value } }))}/></Field>
            <Field label="Address"><input value={company.address} onChange={e => setWorkspace(previous => ({ ...previous, company: { ...previous.company, address: e.target.value } }))}/></Field>
          </div><div className="settings-actions"><PrimaryButton onClick={() => notify('Company profile saved in this browser.')}><Save size={17}/> Save profile</PrimaryButton></div></SectionCard>
          <SectionCard title="Integrations" icon={<Database size={19}/>}><p className="card-subtitle">These connectors will be enabled after the backend contract is agreed.</p><div className="integration-list">{['Customer email (MCP)', 'Knowledge & pricing', 'AI proposal pipeline', 'Proposal sending', '3-day follow-ups'].map(name => <div key={name}><span>{name}</span><Badge tone="neutral">Not connected</Badge></div>)}</div></SectionCard></div>
        </>}
      </main>
    </div>

    <nav className="mobile-nav" aria-label="Mobile navigation">{[WORKSPACE_NAV[0], WORKSPACE_NAV[1], WORKSPACE_NAV[2], WORKSPACE_NAV[5]].map(item => navButton(item, true))}</nav>
    {menuOpen && <button className="menu-overlay" aria-label="Close navigation menu" onClick={() => setMenuOpen(false)}/>}
    {toast && <div className="toast" role="status"><CheckCircle2 size={18}/><span>{toast}</span><button aria-label="Dismiss message" onClick={() => setToast('')}><X size={16}/></button></div>}
  </div>;
}
