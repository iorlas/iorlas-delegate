import { createRoot } from 'react-dom/client';
import App from './App';
import { defined } from './value';
import './style.css';

async function boot() {
  if (import.meta.env.VITE_FIXTURES === '1') {
    const { installFixtures } = await import('./fixtures');
    installFixtures();
  }
  createRoot(defined(document.getElementById('root'))).render(<App />);
}
void boot();
