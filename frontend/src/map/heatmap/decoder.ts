import type { DecodedHeatmap, HeatmapInput } from './types';

export interface DecodeRequest {
  readonly id: number;
  readonly input: HeatmapInput;
}
export type DecodeReply =
  | { readonly id: number; readonly heatmap: DecodedHeatmap }
  | { readonly id: number; readonly error: string };

/** Sends heatmap responses to the decode worker and resolves with the packed buffers. */
export class HeatmapDecoder {
  private readonly worker = new Worker(new URL('./heatmap.worker.ts', import.meta.url), {
    type: 'module',
  });
  private readonly pending = new Map<
    number,
    { resolve: (h: DecodedHeatmap) => void; reject: (e: Error) => void }
  >();
  private nextId = 0;

  constructor() {
    this.worker.onmessage = ({ data }: MessageEvent<DecodeReply>) => {
      const request = this.pending.get(data.id);
      this.pending.delete(data.id);
      if ('error' in data) request?.reject(new Error(data.error));
      else request?.resolve(data.heatmap);
    };
    this.worker.onerror = (event) =>
      this.failAll(new Error(event.message || 'heatmap worker failed'));
  }

  decode(input: HeatmapInput): Promise<DecodedHeatmap> {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage({ id, input } satisfies DecodeRequest);
    });
  }

  terminate(): void {
    this.worker.terminate();
    this.failAll(new Error('heatmap decoder stopped'));
  }

  private failAll(error: Error): void {
    for (const request of this.pending.values()) request.reject(error);
    this.pending.clear();
  }
}
