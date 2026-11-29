import type { ReactNode } from 'react';
import { AlertTriangle, CheckCircle2, Info, Sparkles } from 'lucide-react';

type Tone = 'teal' | 'amber' | 'blue' | 'neutral' | 'red';

export function Badge({ children, tone = 'neutral' }: { children: ReactNode; tone?: Tone }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function SectionHead({ title, detail, aside }: { title: string; detail?: string; aside?: ReactNode }) {
  return <div className="section-head"><div><h2>{title}</h2>{detail && <p>{detail}</p>}</div>{aside}</div>;
}

export function InfoBox({ children, tone = 'blue', title }: { children: ReactNode; tone?: Tone; title: string }) {
  const Icon = tone === 'amber' || tone === 'red' ? AlertTriangle : tone === 'teal' ? CheckCircle2 : Info;
  return <div className={`info-box info-${tone}`}><Icon size={17} className="flex-shrink" /><div><strong>{title}</strong><p>{children}</p></div></div>;
}

export function SectionCard({ children, title, icon, aside, className = '' }: { children: ReactNode; title?: string; icon?: ReactNode; aside?: ReactNode; className?: string }) {
  return <section className={`card ${className}`}>{title && <div className="card-head"><h3>{icon}{title}</h3>{aside}</div>}{children}</section>;
}

export function EmptyState({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="empty-state"><div className="empty-icon"><Sparkles size={24}/></div><h3>{title}</h3><p>{description}</p>{action}</div>;
}

export function Field({ label, required, children, hint }: { label: string; required?: boolean; children: ReactNode; hint?: string }) {
  return <label className="field"><span className="field-label">{label}{required && <b aria-label="required"> *</b>}</span>{children}{hint && <span className="field-hint">{hint}</span>}</label>;
}
