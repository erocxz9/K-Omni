import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "OMNI",
  description: "Local coding agent powered by your own Ollama models",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
