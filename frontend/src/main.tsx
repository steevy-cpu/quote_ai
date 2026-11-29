import React from 'react';
import ReactDOM from 'react-dom/client';
import GreenviewWorkspace from './GreenviewWorkspace';
import './styles.css';

if (window.location.pathname === '/' && new URLSearchParams(window.location.search).has('demo')) {
  window.location.replace('/staff');
}
const staff = window.location.pathname.replace(/\/$/, '') === '/staff';
document.title = staff ? 'QuoteAI | Greenview staff workspace' : 'Greenview Services | Request a quote';
const App = staff ? React.lazy(() => import('./StaffWorkspace')) : GreenviewWorkspace;
ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <React.Suspense><App /></React.Suspense>
  </React.StrictMode>,
);
