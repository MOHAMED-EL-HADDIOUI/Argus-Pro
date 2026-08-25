/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** REST base, e.g. https://argus.example.org (defaults to the /api dev proxy). */
  readonly VITE_ARGUS_API?: string;
  /** WebSocket base, e.g. wss://argus.example.org (defaults to same host). */
  readonly VITE_ARGUS_WS?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
