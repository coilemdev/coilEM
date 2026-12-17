import { CrashReportPrompt } from './CrashReportPrompt';
import { watchForPageErrors } from './crashReport';
import React from 'react';
import ReactDOM from 'react-dom/client';

import { App } from './App';
import { parseDesignFile } from './designFile';
import innerLoaf from './surfaceExamples/inner-bread_loaf.coilem?raw';
import outerLoaf from './surfaceExamples/outer-bread_loaf.coilem?raw';
import '../styles/variables.css';
import '../styles/templateselector.css';
import './styles.css';

document.documentElement.dataset.theme = 'coilem-amber';
document.documentElement.dataset.skin = 'fable';

// A shareable New Design shortcut avoids constructing the landing WebGL scene.
// Consume the action so later reloads follow normal startup.
const entryUrl = new URL(window.location.href);
const initialNewDesign = entryUrl.pathname === '/' && entryUrl.searchParams.get('new') === '1';
if (initialNewDesign) {
  entryUrl.searchParams.delete('new');
  window.history.replaceState(window.history.state, '', entryUrl.pathname + entryUrl.search + entryUrl.hash);
}

// Only the development server accepts these two local example shortcuts.
const example = import.meta.env.DEV && entryUrl.pathname === '/' && !initialNewDesign
  ? entryUrl.searchParams.get('example') : null;
const initialExample = example === 'inner-bread_loaf' ? parseDesignFile(innerLoaf)
  : example === 'outer-bread_loaf' ? parseDesignFile(outerLoaf) : undefined;

watchForPageErrors();

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App initialNewDesign={initialNewDesign} initialExample={initialExample} />
    <CrashReportPrompt />
  </React.StrictMode>,
);
