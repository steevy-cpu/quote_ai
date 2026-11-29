import { useEffect, useState } from 'react';
import { Database, RefreshCw } from 'lucide-react';
import { api } from './connectedApi';
import { Badge, Field, SectionCard } from './components';

export const serviceName = (id: string) => id.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
export const unitName = (id: string) => id === 'sq_ft' ? 'sq. ft.' : id;
export const rateLabel = (cents: number | string) => new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 6,
}).format(Number(cents) / 100);

type Capability = { name: string; status: 'Connected' | 'Unavailable' | 'Coming soon' };
export function Integrations({ staffKey }: { staffKey: string }) {
  const [rows, setRows] = useState<Capability[]>([]), [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    setRows([]); setError('');
    api('/api/integrations', staffKey).then(result => { if (active) setRows(result.integrations); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [staffKey, refresh]);
  return <SectionCard title="Integrations" icon={<Database size={19}/>}
    aside={<button className="text-link" onClick={() => setRefresh(v => v + 1)}><RefreshCw size={14}/> Check status</button>}>
    {error ? <p role="alert">{error}</p> : !rows.length ? <p role="status">Checking connections…</p> :
      <div className="integration-list">{rows.map(row => <div key={row.name}><span>{row.name}</span>
        <Badge tone={row.status === 'Connected' ? 'teal' : row.status === 'Unavailable' ? 'red' : 'neutral'}>{row.status}</Badge>
      </div>)}</div>}
  </SectionCard>;
}

type Rate = { service_id: string; unit: string; unit_rate: string };
type Catalog = { version: number; rates: Rate[] };
export function CompanyRates({ staffKey }: { staffKey: string }) {
  const [catalog, setCatalog] = useState<Catalog | null>(null), [error, setError] = useState('');
  const [notice, setNotice] = useState(''), [reload, setReload] = useState(0);
  useEffect(() => {
    let active = true;
    api('/api/pricing', staffKey).then(result => { if (active) { setCatalog(result); setError(''); } })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [staffKey, reload]);
  return <SectionCard title="Company rates" aside={<button className="text-link" onClick={() => setReload(v => v + 1)}>Reload rates</button>}>
    <p className="card-subtitle">Saved rates apply to future quotes. Each existing proposal keeps its saved price.</p>
    {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    {catalog?.rates.map(row => <RateEditor key={row.service_id + catalog.version} row={row} save={async value => {
      setError(''); setNotice('');
      try {
        setCatalog(await api('/api/pricing', staffKey, { service_id: row.service_id, version: catalog.version, unit_rate: value }));
        setNotice(serviceName(row.service_id) + ' rate saved for future quotes.');
      } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    }}/>)}
  </SectionCard>;
}
function RateEditor({ row, save }: { row: Rate; save: (rate: string) => Promise<void> }) {
  const [rate, setRate] = useState(row.unit_rate), [busy, setBusy] = useState(false);
  const label = serviceName(row.service_id), unit = unitName(row.unit);
  return <form className="rate-editor" onSubmit={async e => {
    e.preventDefault(); setBusy(true); try { await save(rate); } finally { setBusy(false); }
  }}>
    <div><h3>{label}</h3><p>Current rate · ${row.unit_rate} per {unit}</p></div>
    <Field label={label + ' USD rate'}><input required inputMode="decimal" maxLength={16} value={rate} onChange={e => setRate(e.target.value)}/></Field>
    <button className="btn btn-secondary" disabled={busy || !rate.trim() || Number(rate) === Number(row.unit_rate)}>
      {Number(rate) === Number(row.unit_rate) ? 'Save rate' : 'Change from $' + row.unit_rate + ' to $' + rate + ' per ' + unit + ' for future quotes'}
    </button>
  </form>;
}
