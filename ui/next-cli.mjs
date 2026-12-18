// Runs the Next.js CLI with its usage telemetry off, however the UI is built or started (scripts and CI set it too).
process.env.NEXT_TELEMETRY_DISABLED ??= "1";
await import("next/dist/bin/next");
