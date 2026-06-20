/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        pulse: {
          bg: "#0a100e",
          panel: "#0f1714",
          card: "#141f1b",
          cardHover: "#1a2823",
          border: "#24332d",
          muted: "#6b7f78",
          text: "#e8f0ed",
          accent: "#00e5b0",
          accentDim: "#00b88a",
          red: "#ff4d6a",
          amber: "#fbbf24",
        },
      },
      fontFamily: {
        sans: ["Inter", "Segoe UI", "system-ui", "sans-serif"],
      },
      boxShadow: {
        glow: "0 0 24px rgba(0, 229, 176, 0.12)",
      },
    },
  },
  plugins: [],
};
