import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import 'virtual:tokens.css';
import './design/global.css';
import { App } from './App';
import { warmMap } from './app/warmMap';
import { formChunk } from './trip/formChunk';

const root = document.getElementById('root');
if (!root) throw new Error('Missing #root element');

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

// The map's files and basemap download while the form mounts, after the form's own chunk.
formChunk.load().then(
  () => warmMap(),
  () => undefined,
);
