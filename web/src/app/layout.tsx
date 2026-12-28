import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "RAGForge AI — Enterprise RAG Architecture Intelligence",
  description:
    "Problem-first, deterministic, architecture-led engineering framework for enterprise RAG applications.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen">{children}</body>
    </html>
  );
}
