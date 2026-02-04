/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** API base URL (e.g., https://api.example.com/api) */
  readonly VITE_API_URL: string
  /** WebSocket URL (e.g., wss://api.example.com/ws) - optional, can be derived from API URL */
  readonly VITE_WS_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
