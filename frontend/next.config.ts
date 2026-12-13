import type { NextConfig } from "next";

// FastAPI backend (backend/app/main.py). Proxied so the browser talks to one origin.
const API_URL = process.env.API_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // ground reports upload photos and short videos through the /api proxy (backend caps each file)
  experimental: { proxyClientMaxBodySize: "100mb" },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_URL}/api/:path*` },
      { source: "/products/:path*", destination: `${API_URL}/products/:path*` },
    ];
  },
};

export default nextConfig;
