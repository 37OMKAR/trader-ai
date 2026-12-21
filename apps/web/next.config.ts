import type { NextConfig } from "next";

// The dashboard calls the API through this same-origin proxy (/api/v1/* -> FastAPI),
// so the browser never makes a cross-origin request and CORS can't block it.
const API_ORIGIN = process.env.API_ORIGIN || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  transpilePackages: ["shared-types"],
  experimental: {
    // A full 14-agent committee run takes 1-3 minutes.
    proxyTimeout: 900_000, // a full LongCat committee run can take several minutes
  },
  async rewrites() {
    return [
      { source: "/api/v1/healthz", destination: `${API_ORIGIN}/healthz` },
      { source: "/api/v1/:path*", destination: `${API_ORIGIN}/api/v1/:path*` },
    ];
  },
};

export default nextConfig;
