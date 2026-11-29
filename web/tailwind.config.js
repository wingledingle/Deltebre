/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Inter"', "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        display: ['"Bricolage Grotesque"', '"Inter"', "ui-sans-serif", "system-ui", "sans-serif"],
      },
      colors: {
        brand: {
          50: "#fff4ed", 100: "#ffe6d4", 200: "#ffc8a8", 300: "#ffa071", 400: "#ff6c38",
          500: "#fe4a11", 600: "#ef3007", 700: "#c62108", 800: "#9d1c0f", 900: "#7e1a10",
        },
        ink: { 950: "#0b0d12", 900: "#12151c", 850: "#181c25", 800: "#1f2430", 700: "#2b3241" },
      },
      boxShadow: {
        card: "0 1px 2px rgba(16,24,40,.04), 0 1px 3px rgba(16,24,40,.08)",
        lift: "0 12px 32px -8px rgba(16,24,40,.18)",
      },
      keyframes: {
        "slide-in": { from: { transform: "translateX(100%)" }, to: { transform: "translateX(0)" } },
        "slide-up": { from: { transform: "translateY(100%)" }, to: { transform: "translateY(0)" } },
        "fade-in": { from: { opacity: 0 }, to: { opacity: 1 } },
        shimmer: { "100%": { transform: "translateX(100%)" } },
      },
      animation: {
        "slide-in": "slide-in .28s cubic-bezier(.2,.8,.2,1)",
        "slide-up": "slide-up .3s cubic-bezier(.2,.8,.2,1)",
        "fade-in": "fade-in .2s ease-out",
      },
    },
  },
  plugins: [],
};
