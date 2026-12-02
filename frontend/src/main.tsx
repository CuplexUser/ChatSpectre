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
import { OverviewPage } from "./pages/OverviewPage";
import { ChannelsPage } from "./pages/ChannelsPage";
import { StreamsPage } from "./pages/StreamsPage";
import { StreamDetailPage } from "./pages/StreamDetailPage";
import { AccountsPage } from "./pages/AccountsPage";
import { AuthorPage } from "./pages/AuthorPage";
import { ClustersPage } from "./pages/ClustersPage";
import { ClusterDetailPage } from "./pages/ClusterDetailPage";
import { OverlapPage } from "./pages/OverlapPage";
import { RunsPage } from "./pages/RunsPage";
import { RingsPage } from "./pages/RingsPage";
import { TuningPage } from "./pages/TuningPage";

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 2000, refetchOnWindowFocus: false } },
});

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <OverviewPage /> },
      { path: "/channels", element: <ChannelsPage /> },
      { path: "/streams", element: <StreamsPage /> },
      { path: "/streams/:videoId", element: <StreamDetailPage /> },
      { path: "/accounts", element: <AccountsPage /> },
      { path: "/accounts/:authorId", element: <AuthorPage /> },
      { path: "/clusters", element: <ClustersPage /> },
      { path: "/clusters/:clusterId", element: <ClusterDetailPage /> },
      { path: "/overlap", element: <OverlapPage /> },
      { path: "/rings", element: <RingsPage /> },
      { path: "/tuning", element: <TuningPage /> },
      { path: "/runs", element: <RunsPage /> },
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
