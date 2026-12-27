/// <reference lib="webworker" />

import { fieldDrawingBuffers, prepareFieldDrawing } from './fieldDrawing';

/** Fetches one position's drawing and prepares it off the page's thread (fieldDrawingStore.ts). */
self.onmessage = async (event: MessageEvent<{ key: string; url: string }>) => {
  const { key, url } = event.data;
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`Field drawing request failed with HTTP ${response.status}.`);
    const drawing = prepareFieldDrawing(await response.arrayBuffer());
    self.postMessage({ key, drawing }, { transfer: fieldDrawingBuffers(drawing) });
  } catch (error) {
    self.postMessage({ key, error: error instanceof Error ? error.message : 'The field drawing failed.' });
  }
};

export {};
