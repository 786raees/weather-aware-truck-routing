// Decodes heatmap responses off the main thread (NFR-P8, ARCHITECTURE §4.4 step 1).
import { decodeHeatmap, transferables } from './pack';
import type { DecodeReply, DecodeRequest } from './decoder';

self.onmessage = ({ data }: MessageEvent<DecodeRequest>) => {
  let reply: DecodeReply;
  try {
    const heatmap = decodeHeatmap(data.input);
    reply = { id: data.id, heatmap };
    postMessage(reply, { transfer: transferables(heatmap) });
  } catch (error) {
    reply = { id: data.id, error: error instanceof Error ? error.message : String(error) };
    postMessage(reply);
  }
};
