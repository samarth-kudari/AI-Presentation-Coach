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
    },
  },
  plugins: [],
};
