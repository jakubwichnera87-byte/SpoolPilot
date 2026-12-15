import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { viteSingleFile } from "vite-plugin-singlefile";
import path from "node:path";

/**
 * Hardening #1: Android WebView loads `file:///android_asset/www/index.html` without
 * `setAllowFileAccessFromFileURLs`. Classic `<script>` (non-ESM IIFE) avoids file:// CORS
 * module blocking on every Android WebView version (minSdk 26+).
 * Also keeps `const MOB_APP_VERSION = ...` markers compatible with `scripts/build_apk_linux.py`.
 */
import fs from "node:fs";

function androidClassicIifePlugin(outHtmlPath: string): Plugin {
  return {
    name: "spoolpilot-android-classic-iife",
    enforce: "post",
    closeBundle() {
      if (!fs.existsSync(outHtmlPath)) return;
      let html = fs.readFileSync(outHtmlPath, "utf-8");
      const openRe = /<script\s+type="module"[^>]*>/;
      const m = openRe.exec(html);
      if (!m) return;
      const tagStart = m.index;
      const codeStart = tagStart + m[0].length;
      // Find matching </script> before </head> (vite-plugin-singlefile inlines the module script inside <head>)
      const headEnd = html.indexOf("</head>");
      const closeTag = "</script>";
      const codeEnd =
        headEnd > codeStart
          ? html.lastIndexOf(closeTag, headEnd)
          : html.indexOf(closeTag, codeStart);
      if (codeEnd < codeStart) {
        throw new Error("androidClassicIifePlugin: could not locate closing </script> tag");
      }
      const jsCode = html.slice(codeStart, codeEnd);
      if (jsCode.length < 50000) {
        throw new Error(`androidClassicIifePlugin: unexpected small JS bundle (${jsCode.length} bytes)`);
      }
      html = html.slice(0, tagStart) + html.slice(codeEnd + closeTag.length);
      const bodyCloseIdx = html.lastIndexOf("</body>");
      if (bodyCloseIdx < 0) {
        throw new Error("androidClassicIifePlugin: missing </body> tag");
      }
      html =
        html.slice(0, bodyCloseIdx) +
        `<script>${jsCode}</script>\n` +
        html.slice(bodyCloseIdx);
      fs.writeFileSync(outHtmlPath, html, "utf-8");
    },
  };
}

export default defineConfig(({ mode }) => {
  const isAndroid = mode === "android";
  const repoRoot = path.resolve(__dirname, "..");

  const androidOutDir = path.resolve(repoRoot, "android/assets/www");

  return {
    base: isAndroid ? "./" : "/",
    define: {
      __SPOOLPILOT_TARGET__: JSON.stringify(isAndroid ? "android" : "pc"),
    },
    plugins: isAndroid
      ? [
          react(),
          viteSingleFile({ removeViteModuleLoader: true }),
          androidClassicIifePlugin(path.join(androidOutDir, "index.html")),
        ]
      : [react()],
    build: {
      // Hardening #5: unified PC output -> frontend/dist/ ; Android -> android/assets/www/
      outDir: isAndroid
        ? path.resolve(repoRoot, "android/assets/www")
        : path.resolve(repoRoot, "frontend/dist"),
      emptyOutDir: !isAndroid, // preserve android/assets/www/seed_bundle.json & icon assets!
      target: "es2020",
      cssTarget: "chrome80",
      sourcemap: false,
      rollupOptions: isAndroid
        ? {
            output: {
              format: "iife",
              inlineDynamicImports: true,
            },
          }
        : undefined,
    },
    server: {
      port: 5173,
      proxy: {
        "/api": "http://127.0.0.1:8090",
        "/ws": { target: "ws://127.0.0.1:8090", ws: true },
        "/thumbnails": "http://127.0.0.1:8090",
        "/photos": "http://127.0.0.1:8090",
      },
    },
  };
});
