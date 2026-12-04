import Box from "@mui/material/Box";
import Chip from "@mui/material/Chip";
import Divider from "@mui/material/Divider";
import Drawer from "@mui/material/Drawer";
import IconButton from "@mui/material/IconButton";
import List from "@mui/material/List";
import ListItemButton from "@mui/material/ListItemButton";
import ListItemIcon from "@mui/material/ListItemIcon";
import ListItemText from "@mui/material/ListItemText";
import Stack from "@mui/material/Stack";
import ToggleButton from "@mui/material/ToggleButton";
import ToggleButtonGroup from "@mui/material/ToggleButtonGroup";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import DashboardIcon from "@mui/icons-material/SpaceDashboard";
import SubscriptionsIcon from "@mui/icons-material/Subscriptions";
import LiveTvIcon from "@mui/icons-material/LiveTv";
import PeopleIcon from "@mui/icons-material/People";
import HubIcon from "@mui/icons-material/Hub";
import JoinInnerIcon from "@mui/icons-material/JoinInner";
import ScienceIcon from "@mui/icons-material/Science";
import GroupWorkIcon from "@mui/icons-material/GroupWork";
import TuneIcon from "@mui/icons-material/Tune";
import DarkModeIcon from "@mui/icons-material/DarkMode";
import LightModeIcon from "@mui/icons-material/LightMode";
import MenuIcon from "@mui/icons-material/Menu";
import MenuOpenIcon from "@mui/icons-material/MenuOpen";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { useStats } from "../api/client";
import { useMode } from "../modeContext";
import { useEmojiDisplay } from "../emojiContext";
import type { EmojiDisplay } from "../lib/emoji";

const NAV = [
  { to: "/", label: "Overview", icon: <DashboardIcon /> },
  { to: "/channels", label: "Channels", icon: <SubscriptionsIcon /> },
  { to: "/streams", label: "Streams", icon: <LiveTvIcon /> },
  { to: "/accounts", label: "Accounts", icon: <PeopleIcon /> },
  { to: "/rings", label: "Copy rings", icon: <GroupWorkIcon /> },
  { to: "/clusters", label: "Paraphrase clusters", icon: <HubIcon /> },
  { to: "/overlap", label: "Cross-channel overlap", icon: <JoinInnerIcon /> },
  { to: "/tuning", label: "Tuning", icon: <TuneIcon /> },
  { to: "/runs", label: "Analysis runs", icon: <ScienceIcon /> },
];

const WIDTH = 236;
const RAIL = 64; // collapsed: icons only
const COLLAPSED_KEY = "cs-nav-collapsed";

export function Layout() {
  const { mode, toggle: onToggleMode } = useMode();
  const { pathname } = useLocation();
  const { data: stats } = useStats();
  const { display: emojiDisplay, setDisplay: setEmojiDisplay } = useEmojiDisplay();
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSED_KEY) === "1");
  useEffect(() => localStorage.setItem(COLLAPSED_KEY, collapsed ? "1" : "0"), [collapsed]);
  const width = collapsed ? RAIL : WIDTH;

  const modeButton = (
    <Tooltip title={mode === "dark" ? "Light mode" : "Dark mode"} placement={collapsed ? "right" : "bottom"}>
      <IconButton size="small" onClick={onToggleMode} aria-label="Toggle color mode">
        {mode === "dark" ? <LightModeIcon fontSize="small" /> : <DarkModeIcon fontSize="small" />}
      </IconButton>
    </Tooltip>
  );
  const collapseButton = (
    <Tooltip title={collapsed ? "Show the menu" : "Hide the menu"} placement={collapsed ? "right" : "bottom"}>
      <IconButton size="small" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? "Show the menu" : "Hide the menu"}>
        {collapsed ? <MenuIcon fontSize="small" /> : <MenuOpenIcon fontSize="small" />}
      </IconButton>
    </Tooltip>
  );

  return (
    <Box sx={{ display: "flex", minHeight: "100vh" }}>
      <Drawer
        variant="permanent"
        sx={{
          width,
          flexShrink: 0,
          transition: "width 150ms",
          "& .MuiDrawer-paper": { width, boxSizing: "border-box", overflowX: "hidden", transition: "width 150ms" },
        }}
      >
        {collapsed ? (
          <Stack sx={{ alignItems: "center", py: 1.75, gap: 1 }}>
            {collapseButton}
            <Box component="img" src="/favicon.svg" alt="ChatSpectre" sx={{ width: 26, height: 26 }} />
          </Stack>
        ) : (
          <Stack direction="row" sx={{ alignItems: "center", pl: 2.5, pr: 1.5, py: 2.25, gap: 1.25 }}>
            <Box component="img" src="/favicon.svg" alt="" sx={{ width: 26, height: 26 }} />
            <Typography sx={{ fontWeight: 700, fontSize: "1.05rem", letterSpacing: "-0.01em", flex: 1 }}>ChatSpectre</Typography>
            {modeButton}
            {collapseButton}
          </Stack>
        )}
        <Divider />
        <List sx={{ px: 1, py: 1.5 }}>
          {NAV.map((item) => {
            const active = item.to === "/" ? pathname === "/" : pathname.startsWith(item.to);
            return (
              <Tooltip key={item.to} title={collapsed ? item.label : ""} placement="right">
                <ListItemButton
                  component={NavLink}
                  to={item.to}
                  selected={active}
                  aria-label={item.label}
                  sx={{ borderRadius: 1.5, mb: 0.25, ...(collapsed && { justifyContent: "center", px: 0 }) }}
                >
                  <ListItemIcon sx={{ minWidth: collapsed ? 0 : 36 }}>{item.icon}</ListItemIcon>
                  {!collapsed && (
                    <ListItemText primary={item.label} slotProps={{ primary: { sx: { fontSize: "0.9rem", fontWeight: active ? 600 : 400 } } }} />
                  )}
                </ListItemButton>
              </Tooltip>
            );
          })}
        </List>
        <Box sx={{ flex: 1 }} />
        <Divider />
        {collapsed ? (
          <Stack sx={{ alignItems: "center", py: 1.5, gap: 1.25 }}>
            {modeButton}
            <Tooltip title={`Worker ${stats ? (stats.worker_alive ? "running" : "offline") : "…"}`} placement="right">
              <Box
                aria-label="Worker status"
                sx={{ width: 10, height: 10, borderRadius: "50%", bgcolor: stats?.worker_alive ? "success.main" : "warning.main" }}
              />
            </Tooltip>
          </Stack>
        ) : (
          <Stack spacing={1} sx={{ p: 2 }}>
            <Stack direction="row" sx={{ alignItems: "center", gap: 1 }}>
              <Typography variant="caption" sx={{ color: "text.secondary", flex: 1 }}>
                Emoji in chat
              </Typography>
              <ToggleButtonGroup
                size="small"
                exclusive
                value={emojiDisplay}
                onChange={(_, v: EmojiDisplay | null) => v && setEmojiDisplay(v)}
                aria-label="How to show emoji in chat text"
                sx={{ "& .MuiToggleButton-root": { px: 0.9, py: 0.1, fontSize: "0.72rem", textTransform: "none" } }}
              >
                <Tooltip title="Show emoji shortcodes as emoji">
                  <ToggleButton value="emoji">😀</ToggleButton>
                </Tooltip>
                <Tooltip title="Hide emoji">
                  <ToggleButton value="hide">off</ToggleButton>
                </Tooltip>
                <Tooltip title="Show the raw :shortcodes:">
                  <ToggleButton value="raw">:a:</ToggleButton>
                </Tooltip>
              </ToggleButtonGroup>
            </Stack>
            <Stack direction="row" sx={{ alignItems: "center", gap: 1 }}>
              <Typography variant="caption" sx={{ color: "text.secondary", flex: 1 }}>
                Worker
              </Typography>
              <Chip
                size="small"
                color={stats?.worker_alive ? "success" : "warning"}
                variant="outlined"
                label={stats ? (stats.worker_alive ? "running" : "offline") : "…"}
              />
            </Stack>
            <Stack direction="row" sx={{ alignItems: "center", gap: 1 }}>
              <Typography variant="caption" sx={{ color: "text.secondary", flex: 1 }}>
                Recording now
              </Typography>
              <Typography variant="caption" sx={{ fontWeight: 600 }}>
                {stats?.recorders.length ?? 0}
              </Typography>
            </Stack>
            <Stack direction="row" sx={{ alignItems: "center", gap: 1 }}>
              <Typography variant="caption" sx={{ color: "text.secondary", flex: 1 }}>
                API quota today
              </Typography>
              <Typography variant="caption" sx={{ fontWeight: 600 }}>
                {stats ? `${stats.quota_used_today.toLocaleString()} / 10,000` : "…"}
              </Typography>
            </Stack>
          </Stack>
        )}
      </Drawer>
      <Box component="main" sx={{ flex: 1, minWidth: 0, px: { xs: 2, md: 4 }, py: 4, maxWidth: 1500 }}>
        <Outlet />
      </Box>
    </Box>
  );
}
