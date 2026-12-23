/** The browser only talks to this server; /api is forwarded to FastAPI so the session cookie stays same-origin. */
const backend = process.env.BACKEND_URL || "http://localhost:8000";
const dev = process.env.NODE_ENV !== "production";
const csp = `default-src 'self'; script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'${dev ? " ws:" : ""}; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`;
export default {
  output: "standalone",
  poweredByHeader: false,
  experimental: { middlewareClientMaxBodySize: "30mb" },
  async rewrites() { return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }]; },
  async headers() { return [{ source: "/((?!api/).*)", headers: [
    { key: "Content-Security-Policy", value: csp }, { key: "X-Content-Type-Options", value: "nosniff" },
    { key: "Referrer-Policy", value: "same-origin" }, { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" } ] }]; },
};
