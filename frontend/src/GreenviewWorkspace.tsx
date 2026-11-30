import { useEffect, useRef, useState, type FormEvent } from 'react';
import { CheckCircle2, Leaf } from 'lucide-react';
import { Field, InfoBox, SectionCard } from './components';
import { api } from './connectedApi';

export default function GreenviewWorkspace() {
  const [requestId] = useState(() => crypto.randomUUID());
  const [name, setName] = useState(''), [email, setEmail] = useState('');
  const [address, setAddress] = useState('');
  const [history, setHistory] = useState<string[]>([]), [message, setMessage] = useState('');
  const [question, setQuestion] = useState(''), [work, setWork] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState('');

  const replyField = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (history.length) replyField.current?.focus();
  }, [history]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError('');
    const messages = [...history, message];
    try {
      const result = await api('/api/intake', undefined, { request_id: requestId, name, email, service_address: address, messages });
      if (result.receipt) setWork(result.receipt.work);
      else {
        setHistory(messages); setQuestion(result.question); setMessage('');
      }
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }

  return <main className="content connected customer-workspace">
    <header className="page-header"><div><p className="eyebrow greenview-brand"><Leaf size={20}/> Greenview Services</p>
      <h1>{work ? 'Request received' : 'What can we help you with?'}</h1></div>
      {(work || question) && <a className="btn btn-secondary" href="/">New request</a>}
    </header>
    {error && <div role="alert"><InfoBox title="Request needs attention" tone="red">{error}</InfoBox></div>}
    {work ? <SectionCard title="Your requested work" icon={<CheckCircle2 size={18}/>}>
      {work.map((item, i) => <p key={i}>{item}</p>)}
      <p>Thank you, {name}. Greenview will review your request.</p>
    </SectionCard> : <SectionCard><form onSubmit={submit} className="connected-form">
      <div className="field-grid"><Field label="Customer name" required><input readOnly={history.length > 0} autoComplete="name" required value={name} onChange={e => setName(e.target.value)} /></Field>
        <Field label="Customer email" required><input readOnly={history.length > 0} autoComplete="email" required type="email" value={email} onChange={e => setEmail(e.target.value)} /></Field></div>
      <Field label="Service address" hint="Where would you like the work done? You can leave this blank for an estimate.">
        <input readOnly={history.length > 0} autoComplete="street-address" maxLength={2500} value={address} onChange={e => setAddress(e.target.value)}/>
      </Field>
      {history.map((m, i) => <p key={i}>{m}</p>)}
      {question && <div id="greenview-question" role="status"><InfoBox title="A question about your request">{question}</InfoBox></div>}
      <Field label={question ? 'Clarification' : 'Requested work'} required>
        <textarea ref={replyField} aria-describedby={question ? 'greenview-question' : undefined} required rows={4} maxLength={2500} value={message} onChange={e => setMessage(e.target.value)}
          placeholder={question ? undefined : 'For example, I’d like someone to mow my lawn before the weekend.'}/>
      </Field>
      <button className="btn btn-primary" disabled={busy}>{busy ? 'Submitting…' : question ? 'Submit clarification' : 'Submit request'}</button>
    </form></SectionCard>}
    <footer className="form-credit">Powered by QuoteAI</footer>
  </main>;
}
