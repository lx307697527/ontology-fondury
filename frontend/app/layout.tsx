import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ontology-fondry",
  description: "LLM 原生的企业知识图谱平台",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body><nav><a href="/">文档与图谱</a><a href="/catalog">本体目录</a><a href="/review">审核队列</a></nav>{children}</body>
    </html>
  );
}
