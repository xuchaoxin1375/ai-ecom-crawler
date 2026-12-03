import { NavLink } from "react-router-dom";
import { cn } from "../../lib/cn";
import { SETTINGS_WORKSPACES } from "./settingsWorkspaces";

export function SettingsWorkspaceNav() {
  return (
    <nav
      className="-mb-px flex gap-1 overflow-x-auto border-b border-line"
      aria-label="设置工作区"
    >
      {SETTINGS_WORKSPACES.map((workspace) => (
        <NavLink
          key={workspace.key}
          to={workspace.path}
          end={workspace.path === "/settings"}
          className={({ isActive }) =>
            cn(
              "shrink-0 border-b-2 px-3 py-2 text-sm font-semibold transition-colors",
              isActive
                ? "border-accent text-accent"
                : "border-transparent text-ink-2 hover:text-ink",
            )
          }
        >
          {workspace.label}
        </NavLink>
      ))}
    </nav>
  );
}
