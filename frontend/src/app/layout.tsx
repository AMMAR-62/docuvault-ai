import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "DocuVault AI — Multi-Tenant Hybrid RAG & Multimodal Engine",
  description: "Enterprise multi-tenant RBAC RAG with Gemini Vision OCR, Qdrant Hybrid RRF, and Cohere Rerank.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-[#090d16] text-slate-100 antialiased">
        {children}
      </body>
    </html>
  );
}
