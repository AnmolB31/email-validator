import { defineConfig, loadEnv, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

/**
 * SEO files that need the site's full address, from VITE_SITE_URL
 * (e.g. https://app.example.com): fills %SITE_URL% in index.html and writes
 * robots.txt and sitemap.xml into the build. Without it, links stay relative
 * and no sitemap is written.
 */
function seoFiles(siteUrl: string): Plugin {
  return {
    name: "seo-files",
    // "pre": before Vite reads the page's links (a raw %SITE_URL% is not a valid URL)
    transformIndexHtml: { order: "pre", handler: (html) => html.split("%SITE_URL%").join(siteUrl) },
    generateBundle() {
      const robots = ["User-agent: *", "Allow: /", "Disallow: /api/", "Disallow: /admin"];
      if (siteUrl) {
        robots.push("", `Sitemap: ${siteUrl}/sitemap.xml`);
        this.emitFile({
          type: "asset",
          fileName: "sitemap.xml",
          source:
            '<?xml version="1.0" encoding="UTF-8"?>\n' +
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
            `  <url><loc>${siteUrl}/</loc></url>\n` +
            "</urlset>\n",
        });
      }
      this.emitFile({ type: "asset", fileName: "robots.txt", source: robots.join("\n") + "\n" });
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const siteUrl = (process.env.VITE_SITE_URL ?? env.VITE_SITE_URL ?? "").trim().replace(/\/+$/, "");
  return {
    plugins: [react(), seoFiles(siteUrl)],
    build: {
      rollupOptions: {
        output: {
          // Vendor code cached separately from app code between deploys
          manualChunks: {
            react: ["react", "react-dom", "react-router-dom"],
            charts: ["recharts"],
          },
        },
      },
    },
    server: {
      port: 5173,
      host: "127.0.0.1",
    },
  };
});
