/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        windowBar: "#736B55",
        canvas: "#FAFBF6",
        player: "#242424",
        olive: "#6F7D50",
        terracotta: "#A8381B",
        sage: "#E4E9D3",
        sageLight: "#F2F4EA",
        amberWarm: "#D97E24",
        creamDot: "#E6E7D5",
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', "Inter", "system-ui", "-apple-system", "sans-serif"],
        display: ["Fraunces", "Georgia", "serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      boxShadow: {
        studio: "0 20px 50px -12px rgba(36, 36, 36, 0.14), 0 4px 16px -4px rgba(115, 107, 85, 0.10)",
        card: "0 2px 10px -2px rgba(36, 36, 36, 0.05)",
      },
    },
  },
  plugins: [],
};
