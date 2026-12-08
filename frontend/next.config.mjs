/**
 * Hosted demo (Render): STATIC_EXPORT=1 builds plain files (out/) that the Python API serves
 * itself, so the demo is one service; the API maps /api, /login and /logout (app/frontend.py).
 * Locally neither is set and the website runs on its own with `next start`.
 * API_PROXY_URL still lets a separate website forward /api to an API elsewhere.
 * @type {import('next').NextConfig}
 */
const api = (process.env.API_PROXY_URL || "").replace(/\/$/, "");
const staticExport = process.env.STATIC_EXPORT === "1";

const nextConfig = staticExport
  ? { output: "export", images: { unoptimized: true } }
  : {
      async rewrites() {
        if (!api) return [];
        return [
          { source: "/api/:path*", destination: `${api}/:path*` },
          { source: "/login", destination: `${api}/auth/login` },
          { source: "/logout", destination: `${api}/auth/logout` },
        ];
      },
    };

export default nextConfig;
