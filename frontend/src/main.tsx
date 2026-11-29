import React from 'react';
import ReactDOM from 'react-dom/client';
import GreenviewWorkspace from './GreenviewWorkspace';
import './styles.css';

// Keep Oleksii's original local demonstration explicitly opt-in.
const App = new URLSearchParams(window.location.search).has('demo')
  ? React.lazy(() => import('./App')) : GreenviewWorkspace;
ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <React.Suspense><App /></React.Suspense>
  </React.StrictMode>,
);
