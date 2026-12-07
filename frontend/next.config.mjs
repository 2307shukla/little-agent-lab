/**
 * Hosted demo (Render): the website forwards /api, /login and /logout to the API service, so the
 * browser talks to one address and the sign-in cookie works, like the HTTPS gateway does locally.
 * Locally API_PROXY_URL is unset and nothing changes.
 * @type {import('next').NextConfig}
 */
const api = (process.env.API_PROXY_URL || "").replace(/\/$/, "");

const nextConfig = {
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
