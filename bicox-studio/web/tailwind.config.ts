import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0d0b14",
        violet: "#9b72ff",
        gold: "#f1c778",
      },
    },
  },
  plugins: [],
};

export default config;
