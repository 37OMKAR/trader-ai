
// Trader Pro design tokens — "porcelain desk": a calm daylight surface for long reading sessions.
// Lapis marks anything you can act on; green/red are reserved for gains and losses only.
/** @type {import("tailwindcss").Config} */
module.exports = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#EEF1F4",     // app ground
        surface: "#FFFFFF",   // panels
        sunk: "#F6F8FA",      // inputs, table stripes
        ink: "#15202B",       // primary text
        muted: "#5A6675",     // secondary text
        faint: "#8B95A3",     // tertiary text, axes
        rule: "#DCE1E7",      // hairlines and borders
        lapis: { DEFAULT: "#2547D0", soft: "#E8EDFC", deep: "#1A3399" },
        gain: { DEFAULT: "#0B7A5E", soft: "#E3F3EE" },
        loss: { DEFAULT: "#BF3A2B", soft: "#FBEAE7" },
        caution: { DEFAULT: "#9A6A0B", soft: "#FBF2DC" },
      },
      fontFamily: {
        sans: ['"Schibsted Grotesk Variable"', "system-ui", "sans-serif"],
      },
      fontSize: {
        // modular scale ~1.2 for a dense information UI
        xxs: ["0.72rem", { lineHeight: "1.05rem" }],
        xs: ["0.8rem", { lineHeight: "1.15rem" }],
        sm: ["0.875rem", { lineHeight: "1.3rem" }],
        base: ["0.95rem", { lineHeight: "1.45rem" }],
        lg: ["1.125rem", { lineHeight: "1.55rem" }],
        xl: ["1.4rem", { lineHeight: "1.8rem" }],
        "2xl": ["1.85rem", { lineHeight: "2.15rem" }],
        "3xl": ["2.4rem", { lineHeight: "2.6rem" }],
      },
      borderRadius: { DEFAULT: "6px", md: "8px", lg: "12px" },
    },
  },
  plugins: [],
};
