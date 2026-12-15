/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bambu: {
          500: "#00AE42",
          600: "#009438",
          400: "#22C55E",
        },
        cockpit: {
          bg: "#0B0F14",
          panel: "#111821",
          card: "#161F2B",
          border: "#233041",
          muted: "#8A9BB0",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
};
