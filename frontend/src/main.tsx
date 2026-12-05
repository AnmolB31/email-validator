import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { AuthProvider } from "./auth/AuthContext";
import { CreditsProvider } from "./credits/CreditsContext";
import { CurrencyProvider } from "./currency/CurrencyContext";
import { ThemeProvider } from "./theme/ThemeProvider";
import "./index.css";

// Google sign-in only works on origins registered in Google Cloud Console,
// and http://127.0.0.1:5173 is a different origin from http://localhost:5173.
// In development, always use localhost so "Continue with Google" works.
if (import.meta.env.DEV && window.location.hostname === "127.0.0.1") {
  const url = new URL(window.location.href);
  url.hostname = "localhost";
  window.location.replace(url.toString());
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider>
      <BrowserRouter>
        <AuthProvider>
          <CurrencyProvider>
            <CreditsProvider>
              <App />
            </CreditsProvider>
          </CurrencyProvider>
        </AuthProvider>
      </BrowserRouter>
    </ThemeProvider>
  </StrictMode>
);
