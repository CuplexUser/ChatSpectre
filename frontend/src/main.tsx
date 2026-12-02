import { StrictMode, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import CssBaseline from "@mui/material/CssBaseline";
import { ThemeProvider } from "@mui/material/styles";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, RouterProvider } from "react-router";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import { buildTheme } from "./theme";
import { ModeContext, type Mode } from "./modeContext";
import { EmojiDisplayContext } from "./emojiContext";
import type { EmojiDisplay } from "./lib/emoji";
import { Layout } from "./components/Layout";

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 2000, refetchOnWindowFocus: false } },
});

// Each page loads on its first visit, so the charts, data grid and emoji table stay out of the first download.
const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", lazy: async () => ({ Component: (await import("./pages/OverviewPage")).OverviewPage }) },
      { path: "/channels", lazy: async () => ({ Component: (await import("./pages/ChannelsPage")).ChannelsPage }) },
      { path: "/streams", lazy: async () => ({ Component: (await import("./pages/StreamsPage")).StreamsPage }) },
      { path: "/streams/:videoId", lazy: async () => ({ Component: (await import("./pages/StreamDetailPage")).StreamDetailPage }) },
      { path: "/accounts", lazy: async () => ({ Component: (await import("./pages/AccountsPage")).AccountsPage }) },
      { path: "/accounts/:authorId", lazy: async () => ({ Component: (await import("./pages/AuthorPage")).AuthorPage }) },
      { path: "/clusters", lazy: async () => ({ Component: (await import("./pages/ClustersPage")).ClustersPage }) },
      { path: "/clusters/:clusterId", lazy: async () => ({ Component: (await import("./pages/ClusterDetailPage")).ClusterDetailPage }) },
      { path: "/overlap", lazy: async () => ({ Component: (await import("./pages/OverlapPage")).OverlapPage }) },
      { path: "/rings", lazy: async () => ({ Component: (await import("./pages/RingsPage")).RingsPage }) },
      { path: "/tuning", lazy: async () => ({ Component: (await import("./pages/TuningPage")).TuningPage }) },
      { path: "/runs", lazy: async () => ({ Component: (await import("./pages/RunsPage")).RunsPage }) },
    ],
  },
]);

function App() {
  const [mode, setMode] = useState<Mode>(() => (localStorage.getItem("cs-mode") as Mode | null) ?? "dark");
  const theme = useMemo(() => buildTheme(mode), [mode]);
  const ctx = useMemo(
    () => ({
      mode,
      toggle: () => {
        const next = mode === "dark" ? "light" : "dark";
        localStorage.setItem("cs-mode", next);
        setMode(next);
      },
    }),
    [mode],
  );
  const [emojiDisplay, setEmojiDisplay] = useState<EmojiDisplay>(
    () => (localStorage.getItem("cs-emoji") as EmojiDisplay | null) ?? "emoji",
  );
  const emojiCtx = useMemo(
    () => ({
      display: emojiDisplay,
      setDisplay: (d: EmojiDisplay) => {
        localStorage.setItem("cs-emoji", d);
        setEmojiDisplay(d);
      },
    }),
    [emojiDisplay],
  );

  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <ModeContext.Provider value={ctx}>
        <EmojiDisplayContext.Provider value={emojiCtx}>
          <RouterProvider router={router} />
        </EmojiDisplayContext.Provider>
      </ModeContext.Provider>
    </ThemeProvider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
