/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        windowBar: "#1E293B",
        canvas: "#F8FAFC",
        player: "#0F172A",
        olive: "#2563EB",
        terracotta: "#EF4444",
        sage: "#EFF6FF",
        sageLight: "#FFFFFF",
        amberWarm: "#F59E0B",
        creamDot: "#DBEAFE",
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', "Inter", "system-ui", "-apple-system", "sans-serif"],
        display: ["Outfit", '"Plus Jakarta Sans"', "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      boxShadow: {
        studio: "0 24px 55px -12px rgba(15, 23, 42, 0.16), 0 6px 20px -4px rgba(37, 99, 235, 0.10)",
        card: "0 2px 10px -2px rgba(15, 23, 42, 0.06)",
      },
    },
  },
  plugins: [],
};
