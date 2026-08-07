/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Optional override for the transport WebSocket hostname (no port).
   *  Only needed for local dev where Vite (5173) and uvicorn (8000) run
   *  as separate processes on different ports -- see shared/wsBase.ts. */
  readonly VITE_WS_HOST?: string;
  /** Optional override for the transport WebSocket port. */
  readonly VITE_WS_PORT?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}