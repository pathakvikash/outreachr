import type { NextConfig } from "next";

// Static export: `pnpm build` writes a fully static site to `out/`.
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
};

export default nextConfig;
