import { useState, type ReactNode } from 'react';
import { ChevronRight, Menu, Search, Sparkles, X, type LucideIcon } from 'lucide-react';
import { SectionCard } from './components';

export type NavigationItem<K extends string> = { key: K; label: string; icon: LucideIcon; mobileLabel?: string };

type LayoutProps<K extends string> = {
  screen: K; home: K; navigate: (key: K) => void;
  navigation: NavigationItem<K>[]; mobile: NavigationItem<K>[]; tools?: NavigationItem<K>[];
  company: string; subtitle: string; search: string; onSearch: (value: string) => void;
  account: ReactNode; children: ReactNode;
};

export function WorkspaceLayout<K extends string>(props: LayoutProps<K>) {
  const [menuOpen, setMenuOpen] = useState(false);
  function go(key: K) {
    setMenuOpen(false);
    props.navigate(key);
  }
  function link(item: NavigationItem<K>, mobile = false) {
    const active = props.screen === item.key;
    return <button key={item.key} className={`${mobile ? 'mobile-link' : 'nav-link'} ${active ? 'active' : ''}`}
      onClick={() => go(item.key)} aria-current={active ? 'page' : undefined}>
      <item.icon size={mobile ? 19 : 18}/><span>{(mobile && item.mobileLabel) || item.label}</span>
    </button>;
  }
  return <div className="app-shell">
    <aside className={`sidebar ${menuOpen ? 'sidebar-open' : ''}`}>
      <button className="brand" onClick={() => go(props.home)}><span className="brand-icon"><Sparkles size={18}/></span><span>quote<span className="brand-highlight">ai</span></span></button>
      <div className="nav-caption">WORKSPACE</div>
      <nav aria-label="Workspace navigation" className="sidebar-nav">{props.navigation.map(item => link(item))}</nav>
      {props.tools && <><div className="sidebar-divider"/><div className="nav-caption">TOOLS</div>
        <nav aria-label="Tools">{props.tools.map(item => link(item))}</nav></>}
      <div className="sidebar-bottom"><div className="workspace-avatar">G</div><div><strong>{props.company}</strong><small>{props.subtitle}</small></div></div>
    </aside>
    <div className="main-area"><div className="topbar">
      <button className="menu-toggle" onClick={() => setMenuOpen(!menuOpen)} aria-expanded={menuOpen} aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}>{menuOpen ? <X size={20}/> : <Menu size={20}/>}</button>
      <div className="topbar-search"><Search size={18}/><input aria-label="Search customer requests" placeholder="Search requests, customers..." value={props.search} onChange={event => { setMenuOpen(false); props.onSearch(event.target.value); }}/></div>
      <div className="topbar-right">{props.account}</div>
    </div><main className="content">{props.children}</main></div>
    <nav className="mobile-nav" aria-label="Mobile navigation" style={{ gridTemplateColumns: `repeat(${props.mobile.length}, 1fr)` }}>{props.mobile.map(item => link(item, true))}</nav>
    {menuOpen && <button className="menu-overlay" aria-label="Close navigation menu" onClick={() => setMenuOpen(false)}/>}
  </div>;
}

export function PageHeader({ eyebrow, title, description, action }: { eyebrow: string; title: string; description?: string; action?: ReactNode }) {
  return <header className="page-header"><div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1>{description && <p className="page-description">{description}</p>}</div>{action && <div className="page-actions">{action}</div>}</header>;
}

export function StatCard({ label, value, icon: Icon, hint }: { label: string; value: number | string; icon: LucideIcon; hint?: string }) {
  return <SectionCard className="stat-card"><div className="stat-top"><span>{label}</span><Icon size={19}/></div><div className="stat-value">{value}</div>{hint && <p>{hint}</p>}</SectionCard>;
}

export function RequestRow({ name, title, detail, badge, onClick }: { name: string; title: string; detail: string; badge: ReactNode; onClick: () => void }) {
  return <button className="request-row" onClick={onClick}><div className="request-initial">{name.trim().split(/\s+/).map(p => p[0]).slice(0, 2).join('')}</div>
    <div className="request-copy"><strong>{title}</strong><small>{detail}</small></div>{badge}<ChevronRight className="request-chevron" size={18}/></button>;
}
