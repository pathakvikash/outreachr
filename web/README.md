# outreachr web

Static front end for the outreachr API. It has no server code and no secrets. The browser talks straight to the API you configure in Settings. Nothing is sent to Vercel. No analytics, no external fonts or CDNs.

## Run locally

```bash
cd web
pnpm install
pnpm dev        # http://localhost:3000
pnpm test       # NDJSON splitter test (node:test)
pnpm lint
```

Start the API first, from the repo root: `uvicorn api:app --port 8000`.

## Build

```bash
pnpm build      # static site in out/
```

`next.config.ts` sets `output: "export"`. The build uses webpack (`next build --webpack`) so it also works in sandboxes that cannot open local ports. Next.js telemetry is disabled in the scripts.

## Deploy on Vercel

1. Import the repository in Vercel.
2. Set Root Directory to `web`. Framework preset: Next.js. No environment variables.
3. Deploy.

## First run: Settings

Open `/settings`, enter the API base URL (default `http://localhost:8000`) and an optional token, press Save, then Test connection. Values are kept in `localStorage`.

- An API on another machine needs `OUTREACHR_API_TOKEN` (enter the same token in Settings) and this site's origin in `OUTREACHR_ALLOWED_ORIGINS`.
- From an https site, browsers allow calls to `http://localhost` (Safari may not). Use `localhost:3000` if so.
