import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { KcPage } from './kc.gen';
import './login/base.css';

if (import.meta.env.DEV) {
  const { pickMock } = await import('./login/mock');
  window.kcContext = pickMock(location.search);
}

const root = document.getElementById('root');
if (root && window.kcContext) {
  createRoot(root).render(
    <StrictMode>
      <KcPage kcContext={window.kcContext} />
    </StrictMode>,
  );
}
