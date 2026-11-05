import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource-variable/familjen-grotesk';
import '@fontsource/fragment-mono/400.css';
import '@fontsource/brygada-1918/400-italic.css';
import '@fontsource/brygada-1918/500-italic.css';
import './styles/tokens.css';
import './styles/base.css';
import './styles/ui.css';
import App from './App';
import { HealthProvider } from './lib/health';
import { ToastProvider } from './ui/toast';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <HealthProvider>
      <ToastProvider>
        <App />
      </ToastProvider>
    </HealthProvider>
  </StrictMode>,
);
