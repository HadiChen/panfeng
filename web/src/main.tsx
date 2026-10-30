import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "@douyinfe/semi-ui/lib/es/_base/base.css";
import { DashboardRouter } from "./app/router";
import "./styles/theme.css";
import "./styles/terminal.css";

const root = document.getElementById("root");
if (!root) throw new Error("dashboard root element is missing");

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 30_000, refetchOnWindowFocus: false },
  },
});

ReactDOM.createRoot(root).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <DashboardRouter />
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
