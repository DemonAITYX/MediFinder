/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "BlinkMacSystemFont", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        clinical: {
          bg: "#F2F6F3",
          surface: "#FFFFFF",
          border: "#E2E8F0",
          ink: "#0F172A",
          muted: "#475569",
          accent: "#1A4B36",
          accentDark: "#123826",
          coral: "#F2784B",
          coralHover: "#E4673A",
          mint: "#EDF4F0",
          mintSoft: "#E3EEE8",
        },
      },
    },
  },
  plugins: [],
};
