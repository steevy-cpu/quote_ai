import React from 'react';
import ReactDOM from 'react-dom/client';
import GreenviewWorkspace from './GreenviewWorkspace';
import './styles.css';

// Keep Oleksii's original local demonstration explicitly opt-in.
const staff = window.location.pathname.replace(/\/$/, '') === '/staff';
document.title = staff ? 'QuoteAI | Greenview staff workspace' : 'Greenview Services | Request a quote';
const App = staff ? React.lazy(() => import('./StaffWorkspace')) : new URLSearchParams(window.location.search).has('demo')
  ? React.lazy(() => import('./App')) : GreenviewWorkspace;
ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <React.Suspense><App /></React.Suspense>
  </React.StrictMode>,
);
