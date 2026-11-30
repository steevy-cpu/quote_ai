import { useEffect, useState } from 'react';
import { Code2, Copy, ExternalLink, Link2 } from 'lucide-react';
import { Field, SectionCard } from './components';
import { api } from './connectedApi';
import { PageHeader } from './WorkspaceLayout';

export default function QuoteFormSharing({ staffKey }: { staffKey: string }) {
  const [url, setUrl] = useState(''), [error, setError] = useState(''), [notice, setNotice] = useState('');
  useEffect(() => {
    let active = true;
    api('/api/quote-form', staffKey)
      .then(result => { if (active) setUrl(new URL('/', result.url).href); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [staffKey]);

  async function copy(value: string, message: string) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice(message);
    } catch {
      setNotice('Select the displayed link or code and copy it manually.');
    }
  }
  const local = url && ['localhost', '127.0.0.1', '[::1]'].includes(new URL(url).hostname);
  const button = `<a href="${url}" style="display:inline-block;padding:12px 20px;border-radius:8px;background:#24614a;color:white;font:600 1rem/1.4 system-ui;text-decoration:none">Request a quote</a>`;
  const frame = `<iframe
  src="${url}"
  title="Request a quote from Greenview Services"
  height="720"
  style="display:block;width:100%;height:clamp(24rem,85vh,52rem);border:0">
</iframe>
<a href="${url}">Open the Greenview quote form in a full page</a>`;
  return <>
    <PageHeader eyebrow="TOOLS" title="Quote form"/>
    {error ? <p role="alert">{error}</p> : !url ? <p role="status">Loading form link…</p> :
      <div className="share-form">
        <SectionCard title="Share quote form" icon={<Link2 size={19}/>}>
          <Field label="Public form URL"><input readOnly value={url} onFocus={e => e.target.select()}/></Field>
          {local && <p className="card-subtitle">Local preview — this link only works on this computer.</p>}
          <div className="action-buttons">
            <button className="btn btn-primary" onClick={() => copy(url, 'Form link copied.')}><Copy size={16}/> Copy link</button>
            <a className="btn btn-secondary" href={url} target="_blank" rel="noopener noreferrer"><ExternalLink size={16}/> Open form</a>
          </div>
        </SectionCard>
        <SectionCard title="Add it to your website" icon={<Code2 size={19}/>}>
          {[
            { label: 'Request a quote button', code: button, action: 'Copy button HTML', rows: 3 },
            { label: 'Embedded quote form', code: frame, action: 'Copy iframe HTML', rows: 7 },
          ].map(option => <div className="share-option" key={option.label}>
            <Field label={option.label}><textarea readOnly rows={option.rows} value={option.code} onFocus={e => e.target.select()}/></Field>
            <button className="btn btn-secondary" onClick={() => copy(option.code, option.label + ' HTML copied.')}><Copy size={15}/> {option.action}</button>
          </div>)}
        </SectionCard>
        <p role="status" aria-live="polite">{notice}</p>
      </div>}
  </>;
}
