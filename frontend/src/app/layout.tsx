import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Enterprise MCP Multi-Agent Copilot",
  description: "SQL + ERP/CRM + RBAC + HITL Approvals + Streaming SSE Audit Logs",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
