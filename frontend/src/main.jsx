import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "./App.jsx";
import { DEMO } from "./demo";
import { BASE } from "./lib";
import "./index.css";

const qc = new QueryClient({
  defaultOptions: { queries: { staleTime: 5 * 60_000, gcTime: 30 * 60_000, retry: 1, refetchOnWindowFocus: false } },
});

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter basename={DEMO ? import.meta.env.BASE_URL.replace(/\/$/, "") : BASE}><App /></BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>
);
