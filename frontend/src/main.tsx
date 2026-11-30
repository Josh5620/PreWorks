import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource/public-sans/500.css';
import '@fontsource/host-grotesk/400.css';
import '@fontsource/host-grotesk/500.css';
import '@fontsource/atkinson-hyperlegible-mono/400.css';
import '@fontsource/atkinson-hyperlegible-mono/500.css';
import './styles/tokens.css';
import './styles/base.css';
import './styles/ui.css';
import App from './App';
import { HealthProvider } from './lib/health';
import { ToastProvider } from './ui/toast';

// Render once the faces are ready, so canvas text never draws in a fallback face.
Promise.all(['500 12px "Public Sans"', '400 12px "Host Grotesk"', '500 12px "Host Grotesk"', '400 12px "Atkinson Hyperlegible Mono"', '500 12px "Atkinson Hyperlegible Mono"'].map((f) => document.fonts.load(f)))
  .catch(() => {})
  .then(() =>
    createRoot(document.getElementById('root')!).render(
      <StrictMode>
        <HealthProvider>
          <ToastProvider>
            <App />
          </ToastProvider>
        </HealthProvider>
      </StrictMode>,
    ),
  );
