import type { NextConfig } from "next";

// Two build modes:
// * default (`npm run build`): Next server + app/api/[...path]/route.ts proxy (used by scripts/start.py in development).
// * desktop export (`OMNI_EXPORT=1 npm run build`): static files in ui/out, served by the Python desktop launcher
//   (omni_desktop.py), which provides the same /api proxy itself. Only .tsx files count as pages here, so the
//   .ts route handler is left out of the export.
const exporting = process.env.OMNI_EXPORT === "1";

const nextConfig: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  ...(exporting ? { output: "export", pageExtensions: ["tsx"], images: { unoptimized: true } } : {}),
};

export default nextConfig;
