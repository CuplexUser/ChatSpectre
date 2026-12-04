import { useEffect, useLayoutEffect, useRef, useState } from "react";
import Button from "@mui/material/Button";
import Checkbox from "@mui/material/Checkbox";
import Divider from "@mui/material/Divider";
import ListItemIcon from "@mui/material/ListItemIcon";
import ListItemText from "@mui/material/ListItemText";
import Menu from "@mui/material/Menu";
import MenuItem from "@mui/material/MenuItem";
import ViewColumnIcon from "@mui/icons-material/ViewColumn";
import type { GridColDef, GridColumnVisibilityModel, GridValidRowModel } from "@mui/x-data-grid";

/** Lower comes first; 0 is always shown. */
export type Priorities = Record<string, number>;

type Chosen = Record<string, boolean>;

/**
 * Shows as many columns as fit the table's width, most important first, so it never needs a sideways scrollbar that
 * sits out of sight below a long table. Columns the user shows or hides by hand stay that way (kept per table).
 */
export function useFitColumns<R extends GridValidRowModel>(
  columns: GridColDef<R>[],
  priorities: Priorities,
  storageKey: string,
  /** Pixels to leave free, such as for a fixed-height grid's own vertical scrollbar. */
  reserve = 0,
) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [chosen, setChosen] = useState<Chosen>(() => {
    try {
      return JSON.parse(localStorage.getItem(storageKey) ?? "{}") as Chosen;
    } catch {
      return {};
    }
  });
  useEffect(() => localStorage.setItem(storageKey, JSON.stringify(chosen)), [storageKey, chosen]);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const colWidth = (c: GridColDef<R>) => (c.flex ? (c.minWidth ?? 100) : (c.width ?? 100));
  const priority = (c: GridColDef<R>) => priorities[c.field] ?? 99;
  const model: GridColumnVisibilityModel = {};
  let used = 0;
  for (const c of columns) {
    if (priority(c) === 0 || chosen[c.field] === true) {
      model[c.field] = true;
      used += colWidth(c);
    }
  }
  const available = width ? width - 2 - reserve : Infinity; // before the first measurement, show everything
  for (const c of [...columns].sort((a, b) => priority(a) - priority(b))) {
    if (c.field in model) continue;
    const fits = chosen[c.field] !== false && used + colWidth(c) <= available;
    model[c.field] = fits;
    if (fits) used += colWidth(c);
  }

  // Only what the button needs, so it takes any table's columns.
  const optional = columns.filter((c) => priority(c) !== 0).map((c) => ({ field: c.field, headerName: c.headerName }));
  return {
    ref,
    model,
    optional,
    hidden: optional.filter((c) => !model[c.field]),
    overflow: used > available,
    /** Show or hide a column by hand. */
    choose: (field: string, show: boolean) => setChosen((c) => ({ ...c, [field]: show })),
    /** Take back manual choices and fit to the width again. */
    reset: () => setChosen({}),
    manual: Object.keys(chosen).length > 0,
    /** Something to tell the user: columns are hidden, the table overflows, or columns were picked by hand. */
    needed: optional.some((c) => !model[c.field]) || used > available || Object.keys(chosen).length > 0,
    /** For DataGrid's own "Hide column" menu: record what changed as a manual choice. */
    onModelChange: (next: GridColumnVisibilityModel) =>
      setChosen((c) => {
        const out = { ...c };
        for (const [field, show] of Object.entries(next)) if (show !== model[field]) out[field] = show;
        return out;
      }),
  };
}

type Fit = ReturnType<typeof useFitColumns>;

/** Says how many columns are hidden and lets the user pick which ones to show. */
export function ColumnsButton({ fit }: { fit: Fit }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const n = fit.hidden.length;
  const label = fit.overflow
    ? "Wider than the window: scroll sideways"
    : n
      ? `${n} column${n > 1 ? "s" : ""} hidden to fit`
      : "Columns";
  return (
    <>
      <Button
        size="small"
        startIcon={<ViewColumnIcon />}
        color={n || fit.overflow ? "secondary" : "inherit"}
        onClick={(e) => setAnchor(e.currentTarget)}
        aria-haspopup="menu"
      >
        {label}
      </Button>
      <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
        {fit.optional.map((c) => {
          const shown = !!fit.model[c.field];
          return (
            <MenuItem key={c.field} dense onClick={() => fit.choose(c.field, !shown)}>
              <ListItemIcon>
                <Checkbox edge="start" size="small" checked={shown} tabIndex={-1} disableRipple sx={{ p: 0 }} />
              </ListItemIcon>
              <ListItemText primary={c.headerName ?? c.field} />
            </MenuItem>
          );
        })}
        <Divider />
        <MenuItem dense disabled={!fit.manual} onClick={fit.reset}>
          <ListItemText inset primary="Fit to the window again" />
        </MenuItem>
      </Menu>
    </>
  );
}
