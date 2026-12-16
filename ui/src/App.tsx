import React, { useEffect } from "react";
import { Shell } from "./components/Shell";
import { BackupRestoreModal } from "./components/settings/BackupRestoreModal";
import { DashboardScreen } from "./screens/DashboardScreen";
import { SpoolsScreen } from "./screens/SpoolsScreen";
import { HistoryScreen } from "./screens/HistoryScreen";
import { GcodeWizardScreen } from "./screens/GcodeWizardScreen";
import { SettingsScreen } from "./screens/SettingsScreen";
import { useAppStore } from "./store/useAppStore";

export const App: React.FC = () => {
  const activeTab = useAppStore((s) => s.activeTab);
  const backupFile = useAppStore((s) => s.backupFile);
  const boot = useAppStore((s) => s.boot);

  useEffect(() => {
    void boot();
  }, [boot]);

  return (
    <Shell>
      {activeTab === "dashboard" && <DashboardScreen />}
      {activeTab === "spools" && <SpoolsScreen />}
      {activeTab === "history" && <HistoryScreen />}
      {activeTab === "gcode" && <GcodeWizardScreen />}
      {activeTab === "settings" && <SettingsScreen />}
      {backupFile !== null && <BackupRestoreModal raw={backupFile} />}
    </Shell>
  );
};

export default App;
