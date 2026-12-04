import type { NextConfig } from "next";

// Local desktop UI: everything is fetched at runtime from the OMNI backend through app/api/[...path].
const nextConfig: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
};

export default nextConfig;
