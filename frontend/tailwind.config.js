/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        clinical: {
          bg: "#FAFAFA",
          surface: "#FFFFFF",
          border: "#E2E8F0",
          ink: "#0F172A",
          muted: "#475569",
          accent: "#0F766E",
        },
      },
    },
  },
  plugins: [],
};
