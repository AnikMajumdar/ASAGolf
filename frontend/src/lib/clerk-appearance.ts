/**
 * Clerk's components styled with the dashboard's design tokens (docs/design-system.md): dark surfaces, Aggie Gold for
 * the primary action. Plain values, so no theme package is needed.
 */
export const clerkAppearance = {
  variables: {
    colorPrimary: "#ffbf00",
    colorPrimaryForeground: "#05080f",
    colorBackground: "#0d1322",
    colorForeground: "#e9eef7",
    colorMuted: "#111a2d",
    colorMutedForeground: "#a4b0c3",
    colorNeutral: "#e9eef7",
    colorInput: "#090e19",
    colorInputForeground: "#e9eef7",
    colorBorder: "rgb(255 255 255 / 0.12)",
    colorRing: "#ffca3a",
    colorDanger: "#f2876b",
    colorSuccess: "#4fdc98",
    colorShadow: "rgb(0 0 0 / 0.6)",
    fontFamily: "var(--font-geist-sans), ui-sans-serif, system-ui, sans-serif",
    borderRadius: "0.75rem",
  },
  captcha: { theme: "dark" as const },
};
