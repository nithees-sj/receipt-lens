import '@fontsource-variable/schibsted-grotesk';
import '@fontsource-variable/sometype-mono';
import './styles/tokens.css';
import './styles/base.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './app/App';
import { config } from './app/config';

async function start(): Promise<void> {
  if (config.mock) {
    // Mock mode serves sample data from the browser, for design review without a backend.
    const { startMocks } = await import('./mocks/browser');
    await startMocks();
  }
  const root = document.getElementById('root');
  if (!root) throw new Error('The page has no #root element');
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}

void start();
