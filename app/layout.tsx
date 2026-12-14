import type { Metadata } from "next";
import { Inter, Noto_Sans_Tamil, Plus_Jakarta_Sans } from "next/font/google";
import { ThemeProvider } from "@/components/theme/ThemeProvider";
import { Toaster } from "@/components/feedback/Toaster";
import { CartConflictDialog } from "@/components/layout/CartConflictDialog";
import { MfaSignInDialog } from "@/components/auth/MfaSignInDialog";
import { ReauthDialog } from "@/components/auth/ReauthDialog";
import { ServiceWorkerRegistrar } from "@/components/layout/ServiceWorkerRegistrar";
import "./globals.css";

// Headings and display type.
const jakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  weight: ["500", "600", "700", "800"],
  variable: "--font-plus-jakarta",
});

// Reading text, labels, tables and money.
const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
});

// Neither Latin face carries Tamil glyphs, so Tamil text falls through to this.
const tamil = Noto_Sans_Tamil({
  subsets: ["tamil"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-tamil",
  preload: false,
});

export const metadata: Metadata = {
  title: "J Eats — Campus cafeteria & peer delivery",
  description: "Smart campus cafeteria and peer-to-peer delivery for the University of Sri Jayewardenepura.",
  appleWebApp: { capable: true, title: "J Eats", statusBarStyle: "default" },
  icons: { apple: "/icons/apple-touch-icon.png" },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className={`${jakarta.variable} ${inter.variable} ${tamil.variable} antialiased`}>
        <ThemeProvider>
          {children}
          <Toaster />
          <CartConflictDialog />
          <ReauthDialog />
          <MfaSignInDialog />
          <ServiceWorkerRegistrar />
        </ThemeProvider>
      </body>
    </html>
  );
}
