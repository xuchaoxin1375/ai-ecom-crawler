import { contextBridge, ipcRenderer } from "electron";

import type { DesktopApi, InstallProfile } from "../shared/desktop-api";

export type { DesktopApi, InstallProfile } from "../shared/desktop-api";

const api: DesktopApi = {
  getConfig: () => ipcRenderer.invoke("desktop:get-config"),
  check: () => ipcRenderer.invoke("desktop:check"),
  install: (profile: InstallProfile) => ipcRenderer.invoke("desktop:install", profile),
  syncSkills: () => ipcRenderer.invoke("desktop:sync-skills"),
  onSetupOutput(callback) {
    const listener = (_event: Electron.IpcRendererEvent, line: string) => callback(line);
    ipcRenderer.on("desktop:setup-output", listener);
    return () => ipcRenderer.removeListener("desktop:setup-output", listener);
  },
  chooseDataDir: () => ipcRenderer.invoke("desktop:choose-data-dir"),
  start: () => ipcRenderer.invoke("desktop:start"),
  openLogs: () => ipcRenderer.invoke("desktop:open-logs"),
  openOpencodeDocs: () => ipcRenderer.invoke("desktop:open-opencode-docs"),
  quit: () => ipcRenderer.invoke("desktop:quit"),
};

contextBridge.exposeInMainWorld("desktop", api);
