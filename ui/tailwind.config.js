/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bambu: {
          500: "#B9F462",
          600: "#8DCB32",
          400: "#B9F462",
        },
        cockpit: {
          bg: "#0D1014",
          panel: "#171B21",
          card: "#20252D",
          border: "#2B323B",
          muted: "#A3ACBA",
        },
      },
      fontFamily: {
        sans: ["Manrope Variable", "system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
};
