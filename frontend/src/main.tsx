import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource/public-sans/400.css';
import '@fontsource/public-sans/500.css';
import '@fontsource/public-sans/600.css';
import '@fontsource/public-sans/700.css';
import '@fontsource/literata/400.css';
import '@fontsource/literata/500.css';
import './styles/tokens.css';
import './styles/base.css';
import './styles/ui.css';
import App from './App';
import { HealthProvider } from './lib/health';
import { ToastProvider } from './ui/toast';

// Render once the faces are ready, so canvas text never draws in a fallback face.
Promise.all(['400 12px "Public Sans"', '500 12px "Public Sans"', '600 12px "Public Sans"', '400 13px Literata'].map((f) => document.fonts.load(f)))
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
