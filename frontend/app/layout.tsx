import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "CERSAI Search Bot",
  description: "Automated public searches on the CERSAI registry",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="topbar">
          <Link href="/" className="brand">CERSAI Search Bot</Link>
          <nav>
            <Link href="/">New search</Link>
            <Link href="/searches">Search history</Link>
            <Link href="/records">Records</Link>
            <Link href="/agent">Bot agent</Link>
          </nav>
        </header>
        <main className="container">{children}</main>
        <footer className="footer">
          Uses only the public search on cersai.org.in. CAPTCHA, the fee declaration and payment are always done by you.
        </footer>
      </body>
    </html>
  );
}
