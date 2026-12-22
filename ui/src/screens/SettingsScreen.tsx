import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  Cloud,
  CloudDownload,
  Wifi,
  Scale,
  Zap,
  Bell,
  HardDrive,
  QrCode,
  Wrench,
  FileText,
  Download,
  Upload,
  RefreshCw,
  LogOut,
  CheckCircle2,
  Copy,
  Trash2,
  Smartphone,
  KeyRound,
  ExternalLink,
  Plus,
  Edit3,
} from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient } from "../platform/transport";
import { getNativeBridge, isAndroidNativeEnv, parseQrPairingUri } from "../platform/androidBridge";
import { maybeStartAndroidMqtt } from "../store/storeHelpers";
import { Modal } from "../components/Modal";
import { QrScannerModal } from "../components/QrScannerModal";
import { PrinterBindModal } from "../components/settings/PrinterBindModal";
import { RepairAccountingModal } from "../components/settings/RepairAccountingModal";
import { DebugLogsModal } from "../components/settings/DebugLogsModal";
import { ConnectionDiagnosticModal } from "../components/settings/ConnectionDiagnosticModal";
import { RemoteClientCard } from "../components/settings/RemoteClientCard";
import { TestUpdates } from "../components/settings/TestUpdates";
import {
  standaloneCloudLogin,
  standaloneCloudVerify,
  standaloneFetchCloudProfileAndPrinters,
} from "../standalone/bambuCloudAuth";
import {
  evaluateReleaseUpdate,
  getInstalledClientBuild,
  normalizeUpdateChannel,
  shasMatch,
  type GitHubReleasePayload,
  type UpdateChannel,
} from "../standalone/updaterCheck";
import type { Language, PrinterConfig, ThemeMode } from "../types/domain";

interface PairInfoResponse {
  lan_url?: string;
  tailscale_url?: string;
  pair_url?: string;
  pair_deep_link?: string;
  qr_data_uri?: string;
  token?: string;
}

export const SettingsScreen: React.FC = () => {
  const t = useAppStore((s) => s.t);
  const [hasTest] = useState(() => getNativeBridge()?.hasTestInstallation?.() === true);
  const settings = useAppStore((s) => s.settings);
  const dashboard = useAppStore((s) => s.dashboard);
  const pi = dashboard?.pi_server;
  const cloudSession = useAppStore((s) => s.cloudSession);
  const transportMode = useAppStore((s) => s.transportMode);
  const pairing = useAppStore((s) => s.pairing);
  const qrScannerOpen = useAppStore((s) => s.qrScannerOpen);
  const importingCloudHistory = useAppStore((s) => s.importingCloudHistory);
  const setQrScannerOpen = useAppStore((s) => s.setQrScannerOpen);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const setPairingAndConnect = useAppStore((s) => s.setPairingAndConnect);
  const claimQrPairing = useAppStore((s) => s.claimQrPairing);
  const syncMobileBundleFromPc = useAppStore((s) => s.syncMobileBundleFromPc);
  const syncBambuCloudStandalone = useAppStore((s) => s.syncBambuCloudStandalone);
  const setStandaloneCloudSession = useAppStore((s) => s.setStandaloneCloudSession);
  const clearStandaloneCloudSession = useAppStore((s) => s.clearStandaloneCloudSession);
  const importFullCloudHistory = useAppStore((s) => s.importFullCloudHistory);
  const disconnectPc = useAppStore((s) => s.disconnectPc);
  const refreshAll = useAppStore((s) => s.refreshAll);
  const addToast = useAppStore((s) => s.addToast);

  // Cloud auth form
  const [cloudEmail, setCloudEmail] = useState("");
  const [cloudPass, setCloudPass] = useState("");
  const [cloudRegion, setCloudRegion] = useState(settings.bambu_cloud_region || "global");
  const [verifyNeeded, setVerifyNeeded] = useState(false);
  const [verifyMode, setVerifyMode] = useState<"email" | "tfa">("email");
  const [tfaKey, setTfaKey] = useState("");
  const [verifyCode, setVerifyCode] = useState("");
  const [showManualToken, setShowManualToken] = useState(false);
  const [manualCloudToken, setManualCloudToken] = useState("");

  // Extracted Modals open state
  const [printerModalOpen, setPrinterModalOpen] = useState(false);
  const [editingPrinter, setEditingPrinter] = useState<PrinterConfig | null>(null);
  const [diagOpen, setDiagOpen] = useState(false);
  const [repairOpen, setRepairOpen] = useState(false);
  const [logsOpen, setLogsOpen] = useState(false);

  // Pairing
  const [pcUrl, setPcUrl] = useState(pairing.pcBaseUrl);
  const [tsUrl, setTsUrl] = useState(pairing.tailscaleUrl || "");
  const [pcToken, setPcToken] = useState(pairing.pairToken);
  const [pastePairUri, setPastePairUri] = useState("");
  const [pairInfo, setPairInfo] = useState<PairInfoResponse | null>(null);
  const [manualCopy, setManualCopy] = useState("");
  const pairLink = pairInfo?.pair_deep_link || pairInfo?.pair_url || "";
  const copyToken = pairInfo?.token?.trim() || parseQrPairingUri(pairLink)?.token || "";
  const [pairInfoLoading, setPairInfoLoading] = useState(false);
  const [rotatingPair, setRotatingPair] = useState(false);
  const [syncingPcBundle, setSyncingPcBundle] = useState(false);

  // Updater status, SQLite backups overview & Windows autostart
  const clientBuild = getInstalledClientBuild();
  const [updateChannel, setUpdateChannel] = useState<UpdateChannel>(
    clientBuild.channel === "alpha" ? "alpha" : normalizeUpdateChannel(settings.update_channel),
  );
  const [installedBuildSha, setInstalledBuildSha] = useState<string>(clientBuild.sha);
  const [installedChannel, setInstalledChannel] = useState(clientBuild.channel);
  const [updateMsg, setUpdateMsg] = useState<string>("");
  const [updateAvailable, setUpdateAvailable] = useState(false);
  const [updateApkUrl, setUpdateApkUrl] = useState<string>("");
  const [installingUpdate, setInstallingUpdate] = useState(false);
  const [backupsList, setBackupsList] = useState<
    Array<{
      filename?: string;
      name?: string;
      path?: string;
      size_mb?: number;
      created_at?: string;
      mtime?: string;
      folder_label?: string;
    }>
  >([]);
  const [backupBusy, setBackupBusy] = useState(false);
  const [autostart, setAutostart] = useState<{ supported: boolean; enabled: boolean }>({
    supported: false,
    enabled: false,
  });
  const backupInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setPcUrl(pairing.pcBaseUrl);
    setTsUrl(pairing.tailscaleUrl || "");
    setPcToken(pairing.pairToken);
  }, [pairing.pcBaseUrl, pairing.tailscaleUrl, pairing.pairToken]);

  const loadPairInfo = async () => {
    setPairInfoLoading(true);
    try {
      const res = await apiClient.request<PairInfoResponse>("/api/mobile/pair-info");
      setPairInfo(res);
    } catch {
      // ignore
    } finally {
      setPairInfoLoading(false);
    }
  };

  const loadBackupsOverview = async () => {
    if (transportMode === "android_standalone") return;
    try {
      const res = await apiClient.request<{
        existing_backups?: Array<{
          filename?: string;
          name?: string;
          path?: string;
          size_mb?: number;
          created_at?: string;
          mtime?: string;
          folder_label?: string;
        }>;
        backups?: Array<{
          filename?: string;
          name?: string;
          path?: string;
          size_mb?: number;
          created_at?: string;
          mtime?: string;
          folder_label?: string;
        }>;
      }>("/api/backups/overview");
      setBackupsList(res.existing_backups || res.backups || []);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (transportMode === "pc_local") {
      void loadPairInfo();
      apiClient
        .request<{ supported?: boolean; enabled?: boolean }>("/api/desktop/autostart")
        .then((r) => setAutostart({ supported: Boolean(r.supported), enabled: Boolean(r.enabled) }))
        .catch(() => {
          // ignore
        });
      apiClient
        .request<{
          update_channel?: string;
          installed_channel?: string;
          installed_sha?: string;
        }>("/api/updater/status")
        .then((r) => {
          if (r.installed_channel === "test") setInstalledChannel("test");
          else if (r.installed_channel) setInstalledChannel(normalizeUpdateChannel(r.installed_channel));
          if (r.installed_sha) setInstalledBuildSha(String(r.installed_sha));
          if (r.update_channel) setUpdateChannel(normalizeUpdateChannel(r.update_channel));
        })
        .catch(() => {
          // ignore
        });
    }
    if (transportMode !== "android_standalone") {
      void loadBackupsOverview();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [transportMode]);

  const handleRotateQr = async () => {
    setRotatingPair(true);
    try {
      const next = await apiClient.request<PairInfoResponse>("/api/mobile/pair-rotate", {
        method: "POST",
        body: {},
      });
      setPairInfo(next);
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setRotatingPair(false);
    }
  };

  const copyPairValue = async (value: string) => {
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      addToast(t("gcode.copied"), "success");
    } catch {
      // HTTP LAN pages may not have clipboard access. Only show the requested
      // value on demand, in a selectable field, never in the toast history.
      setManualCopy(value);
    }
  };

  const handleSyncPcBundleNow = async () => {
    setSyncingPcBundle(true);
    try {
      const ok = await syncMobileBundleFromPc();
      await refreshAll(true);
      addToast(ok ? t("set.pair_success") : t("common.error"), ok ? "success" : "error");
    } finally {
      setSyncingPcBundle(false);
    }
  };

  const handleCloudLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (transportMode === "android_standalone") {
        const res = await standaloneCloudLogin(cloudEmail.trim(), cloudPass, cloudRegion);
        if (res.status === "verify_code" || res.status === "tfa") {
          setVerifyNeeded(true);
          setVerifyMode(res.status === "tfa" ? "tfa" : "email");
          setTfaKey(String(res.tfaKey || ""));
          addToast(t("work.loginCode"), "info");
          return;
        }
        if (res.status === "ok" && res.accessToken) {
          const { cloudSession: cs, printers: bound } = await standaloneFetchCloudProfileAndPrinters(
            res.accessToken,
            cloudEmail.trim(),
            cloudRegion,
          );
          setStandaloneCloudSession(cs, bound);
          setCloudPass("");
          setVerifyNeeded(false);
          setTfaKey("");
          addToast(t("common.saved"), "success");
          void syncBambuCloudStandalone();
          return;
        }
        addToast(res.message || t("common.error"), "error");
        return;
      }

      const res = await apiClient.request<{
        ok?: boolean;
        status?: string;
        tfa_key?: string;
        needs_code?: boolean;
        needs_verification?: boolean;
        error?: string;
        message?: string;
      }>("/api/cloud/login", {
        method: "POST",
        body: { email: cloudEmail.trim(), password: cloudPass, region: cloudRegion },
      });
      if (res.status === "verify_code" || res.status === "tfa" || res.needs_code || res.needs_verification) {
        setVerifyNeeded(true);
        setVerifyMode(res.status === "tfa" ? "tfa" : "email");
        setTfaKey(String(res.tfa_key || ""));
        addToast(t("work.loginCode"), "info");
      } else if (res.status === "error" || res.ok === false) {
        addToast(res.error || res.message || t("common.error"), "error");
      } else {
        setCloudPass("");
        setVerifyNeeded(false);
        setTfaKey("");
        addToast(t("common.saved"), "success");
        await refreshAll(false);
        if (apiClient.isAndroidEnv()) void syncMobileBundleFromPc();
      }
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleCloudVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (transportMode === "android_standalone") {
        const res = await standaloneCloudVerify({
          email: cloudEmail.trim(),
          code: verifyCode.trim(),
          region: cloudRegion,
          mode: verifyMode,
          tfaKey,
        });
        if (res.status === "ok" && res.accessToken) {
          const { cloudSession: cs, printers: bound } = await standaloneFetchCloudProfileAndPrinters(
            res.accessToken,
            cloudEmail.trim(),
            cloudRegion,
          );
          setStandaloneCloudSession(cs, bound);
          setVerifyNeeded(false);
          setVerifyCode("");
          setTfaKey("");
          setCloudPass("");
          addToast(t("common.saved"), "success");
          void syncBambuCloudStandalone();
          return;
        }
        addToast(res.message || t("common.error"), "error");
        return;
      }

      const res = await apiClient.request<{
        ok?: boolean;
        status?: string;
        error?: string;
        message?: string;
      }>("/api/cloud/verify", {
        method: "POST",
        body: {
          email: cloudEmail.trim(),
          code: verifyCode.trim(),
          region: cloudRegion,
          mode: verifyMode,
          tfa_key: tfaKey,
        },
      });
      if (res.status === "error" || res.ok === false) {
        addToast(res.error || res.message || t("common.error"), "error");
        return;
      }
      setVerifyNeeded(false);
      setVerifyCode("");
      setTfaKey("");
      setCloudPass("");
      addToast(t("common.saved"), "success");
      await refreshAll(false);
      if (apiClient.isAndroidEnv()) void syncMobileBundleFromPc();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleCloudTokenSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualCloudToken.trim()) return;
    try {
      if (transportMode === "android_standalone") {
        const { cloudSession: cs, printers: bound } = await standaloneFetchCloudProfileAndPrinters(
          manualCloudToken.trim(),
          cloudEmail.trim(),
          cloudRegion,
        );
        setStandaloneCloudSession(cs, bound);
        setManualCloudToken("");
        setShowManualToken(false);
        addToast(t("common.saved"), "success");
        void syncBambuCloudStandalone();
        return;
      }

      await apiClient.request("/api/cloud/token", {
        method: "POST",
        body: {
          token: manualCloudToken.trim(),
          email: cloudEmail.trim(),
          region: cloudRegion,
        },
      });
      setManualCloudToken("");
      setShowManualToken(false);
      addToast(t("common.saved"), "success");
      await refreshAll(false);
      if (apiClient.isAndroidEnv()) void syncMobileBundleFromPc();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleReconnectPrinter = async () => {
    try {
      if (transportMode === "android_standalone") {
        const nb = getNativeBridge();
        const { dashboard, cloudSession } = useAppStore.getState();
        const printer = dashboard?.printer_config;
        if (!nb?.refreshPrinterStatus?.()) {
          if (!printer?.serial_number || !nb?.startMqtt ||
              (!(printer.ip_address && printer.access_code) && !(cloudSession?.uid && cloudSession.token))) {
            addToast(t("diag.login"), "error");
            return;
          }
          maybeStartAndroidMqtt(printer, cloudSession);
        }
        addToast(t("diag.retry"), "success");
        return;
      }
      await apiClient.request("/api/printer/reconnect", { method: "POST", body: {} });
      addToast(t("diag.retry"), "success");
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleDeletePrinter = async (printerId: number) => {
    if (!window.confirm(t("set.fleet_remove_confirm"))) return;
    try {
      await apiClient.request(`/api/printers/${printerId}`, { method: "DELETE" });
      addToast(t("common.saved"), "success");
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const openAddPrinterModal = () => {
    setEditingPrinter(null);
    setPrinterModalOpen(true);
  };

  const openEditPrinterModal = (pr: PrinterConfig) => {
    setEditingPrinter(pr);
    setPrinterModalOpen(true);
  };

  const handleCloudLogout = async () => {
    try {
      if (transportMode === "android_standalone") {
        clearStandaloneCloudSession();
        addToast(t("common.saved"), "info");
        return;
      }
      await apiClient.request("/api/cloud/logout", { method: "POST", body: {} });
      clearStandaloneCloudSession();
      addToast(t("common.saved"), "info");
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleCloudSync = async () => {
    try {
      if (transportMode === "android_standalone") {
        const ok = await syncBambuCloudStandalone();
        addToast(ok ? t("common.saved") : t("common.error"), ok ? "success" : "info");
        return;
      }
      await apiClient.request("/api/cloud/sync", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleImportFleet = async () => {
    try {
      if (transportMode === "android_standalone") {
        const tok = String(cloudSession?.token || "").trim();
        if (!tok) {
          addToast(t("work.signIn"), "error");
          return;
        }
        const { cloudSession: cs, printers: bound } = await standaloneFetchCloudProfileAndPrinters(
          tok,
          cloudSession?.email || "",
          cloudSession?.region || cloudRegion,
        );
        setStandaloneCloudSession(cs, bound);
        addToast(t("common.saved"), "success");
        return;
      }
      await apiClient.request("/api/printers/sync-cloud", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleExportBackup = async () => {
    try {
      let json = "";
      if (transportMode === "android_standalone") {
        const st = useAppStore.getState();
        json = JSON.stringify(
          {
            app_name: "SpoolPilot",
            backup_version: clientBuild.version,
            deleted_cloud_task_ids: st.deletedCloudTaskIds,
            spools: st.spools,
            archived_spools: st.archivedSpools,
            prints: st.prints,
            slots: st.slots,
            maintenance_items: st.maintenance,
            maintenance_logs: st.maintenanceLogs,
            shopping_items: st.shoppingItems,
            drying_logs: st.dryingLogs,
            settings: st.settings,
          },
          null,
          2,
        );
      } else {
        const bundle = await apiClient.request<Record<string, unknown>>("/api/backup/export-json");
        json = JSON.stringify(bundle, null, 2);
      }
      const fname = `SpoolPilot_Backup_${new Date().toISOString().slice(0, 19).replace(/:/g, "-")}Z.json`;
      const nb = getNativeBridge();
      if (nb && typeof nb.saveExportViaSafPicker === "function") {
        nb.saveExportViaSafPicker(fname, "application/json", json);
        return;
      }
      if (nb && typeof nb.exportBackupSaf === "function") {
        nb.exportBackupSaf(fname, json);
        return;
      }
      const blob = new Blob([json], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      a.click();
      URL.revokeObjectURL(url);
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleImportBackupClick = () => {
    const nb = getNativeBridge();
    if (nb && typeof nb.openBackupViaSafPicker === "function") {
      nb.openBackupViaSafPicker();
      return;
    }
    if (nb && typeof nb.importBackupSaf === "function") {
      nb.importBackupSaf();
      return;
    }
    backupInputRef.current?.click();
  };

  const handleBackupFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      useAppStore.setState({ backupFile: await file.text() });
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleRunBackupNow = async () => {
    setBackupBusy(true);
    try {
      await apiClient.request("/api/backups/run", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await loadBackupsOverview();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBackupBusy(false);
    }
  };

  const handleRestoreBackup = async (backupPath: string) => {
    if (!window.confirm(`${t("set.backup_restore_btn")}?`)) return;
    setBackupBusy(true);
    try {
      await apiClient.request("/api/backups/restore", {
        method: "POST",
        body: { path: backupPath },
      });
      addToast(t("common.saved"), "success");
      await useAppStore.getState().reloadAfterRestore();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setBackupBusy(false);
    }
  };

  const handleToggleAutostart = async (enabled: boolean) => {
    try {
      const res = await apiClient.request<{ supported?: boolean; enabled?: boolean }>("/api/desktop/autostart", {
        method: "POST",
        body: { enabled, minimized: true },
      });
      setAutostart({ supported: Boolean(res.supported), enabled: Boolean(res.enabled) });
      addToast(t("common.saved"), "success");
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleCheckUpdates = async () => {
    if (clientBuild.channel === "test" || installedChannel === "test") return;
    try {
      const targetChannel: UpdateChannel = updateChannel;
      if (transportMode === "android_standalone" || (pi && transportMode === "android_paired")) {
        const apiUrl =
          targetChannel === "alpha"
            ? "https://api.github.com/repos/jakubwichnera87-byte/SpoolPilot/releases/tags/alpha-latest"
            : "https://api.github.com/repos/jakubwichnera87-byte/SpoolPilot/releases/latest";
        const rel = await apiClient.requestAbsolute<GitHubReleasePayload>(apiUrl, {
          method: "GET",
          timeoutMs: 12000,
        });
        const ev = evaluateReleaseUpdate({
          channel: targetChannel,
          installedVersion: clientBuild.version,
          installedSha: clientBuild.sha,
          installedChannel: clientBuild.channel,
          release: rel,
        });
        setUpdateAvailable(ev.updateAvailable);
        setUpdateApkUrl(ev.apkUrl);
        if (ev.updateAvailable) {
          const verTag = ev.channel === "alpha" && ev.releaseSha ? `alpha (${ev.releaseSha})` : `v${ev.latestVersion}`;
          setUpdateMsg(`${t("set.updater_available")}: ${verTag}`);
        } else if (ev.switchToStable) {
          setUpdateMsg(`${t("set.updater_uptodate")} (v${ev.installedVersion}-alpha${ev.installedSha ? ` • ${ev.installedSha}` : ""})`);
        } else {
          const curTag = ev.installedSha ? `v${ev.installedVersion} • ${ev.installedSha}` : `v${ev.installedVersion}`;
          setUpdateMsg(`${t("set.updater_uptodate")} (${curTag})`);
        }
        return;
      }

      const res = await apiClient.request<{
        update_available?: boolean;
        switch_to_stable_available?: boolean;
        latest_version?: string;
        current_version?: string;
        build_sha?: string;
        installed_sha?: string;
        installed_channel?: string;
        update_channel?: string;
        apk_download_url?: string;
        assets?: { android_apk?: { url?: string } | null };
      }>(`/api/updater/check?force=true&channel=${encodeURIComponent(targetChannel)}`);

      const apkUrl = String(res.apk_download_url || res.assets?.android_apk?.url || "");
      const relSha = String(res.build_sha || "").trim();
      const curVer = String(res.current_version || clientBuild.version || "20.0.13");

      // On Android Paired, compare the PHONE's installed APK SHA/version against the GitHub release (not the PC's!)
      let isUpdateAvail = Boolean(res.update_available);
      let isSwitchStable = Boolean(res.switch_to_stable_available);
      let shownSha = String(res.installed_sha || installedBuildSha || "");

      if (isAndroidNativeEnv() && targetChannel === "alpha" && clientBuild.sha && relSha) {
        isUpdateAvail = !shasMatch(clientBuild.sha, relSha);
        isSwitchStable = false;
        shownSha = clientBuild.sha;
      } else if (isSwitchStable && targetChannel === "stable") {
        // Never falsely claim an older Stable release (v9.5.6) is a "new update" for an Alpha install
        isUpdateAvail = false;
      }

      setUpdateAvailable(isUpdateAvail);
      setUpdateApkUrl(apkUrl);
      if (isUpdateAvail) {
        const label =
          targetChannel === "alpha" && relSha
            ? `alpha (${relSha})`
            : `v${res.latest_version || curVer}`;
        setUpdateMsg(`${t("set.updater_available")}: ${label}`);
      } else {
        const suffix = shownSha ? `v${curVer} • ${shownSha}` : `v${curVer}`;
        setUpdateMsg(`${t("set.updater_uptodate")} (${suffix})`);
      }
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleInstallWindowsUpdate = async () => {
    setInstallingUpdate(true);
    try {
      const res = await apiClient.request<{ ok?: boolean; message?: string; error?: string }>(
        "/api/updater/install-windows",
        { method: "POST", body: { channel: updateChannel }, timeoutMs: 60000 },
      );
      if (res.ok === false) {
        addToast(res.error || res.message || t("common.error"), "error");
      } else {
        addToast(res.message || t("common.saved"), "success");
      }
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setInstallingUpdate(false);
    }
  };

  const isCloudStandalone = transportMode === "android_standalone";
  const cloud = dashboard?.cloud;
  const printers = dashboard?.printers_list || [];

  return (
    <div className="space-y-5 max-w-4xl" data-testid="screen-settings">
      {hasTest && (
        <section data-testid="test-transfer" className="rounded-2xl p-4 bg-sky-500/10 space-y-3">
          <h2 className="font-bold text-sm">{t("set.test_move")}</h2>
          <p className="text-sm">{t("set.test_move_help")}</p>
          {transportMode === "android_standalone" ? (
            <button type="button" data-testid="test-backup-picker" onClick={handleImportBackupClick}
              className="rounded-xl bg-sky-700 px-4 py-2 text-sm font-bold text-white">{t("set.test_pick")}</button>
          ) : <p className="text-sm">{t("set.test_paired")}</p>}
        </section>
      )}
      {/* Appearance & Language */}
      <section className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
        <h2 className="font-bold text-sm uppercase tracking-wider text-slate-400">{t("set.appearance")}</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("set.language")}</span>
            <select
              data-testid="select-language"
              value={settings.language}
              onChange={(e) => void updateSettings({ language: e.target.value as Language })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="en">English</option>
              <option value="pl">Polski</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-xs text-slate-400">{t("set.theme")}</span>
            <select
              data-testid="select-theme"
              value={settings.ui_theme}
              onChange={(e) => void updateSettings({ ui_theme: e.target.value as ThemeMode })}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="dark">{t("set.theme_dark")}</option>
              <option value="light">{t("set.theme_light")}</option>
            </select>
          </label>
        </div>
      </section>

      {/* Bambu Cloud & Fleet */}
      <section className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4">
        <h2 className="font-bold text-sm flex items-center gap-2">
          <Cloud className="w-4 h-4 text-bambu-500" />
          {t("set.section_cloud")}
        </h2>

        {cloud?.authenticated ? (
          <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl bg-bambu-500/10 border border-bambu-500/30">
            <div className="text-xs">
              <div className="text-slate-400">{t("set.cloud_connected_as")}</div>
              <div className="font-bold text-sm text-bambu-400">
                {cloud.email || cloud.uid} ({cloud.region})
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void handleCloudSync()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-bambu-500 text-white"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                {t("set.cloud_sync_now")}
              </button>
              {transportMode !== "android_standalone" && (
                <button
                  type="button"
                  disabled={importingCloudHistory}
                  onClick={() => void importFullCloudHistory()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 disabled:opacity-50 text-bambu-400"
                >
                  <CloudDownload className="w-3.5 h-3.5" />
                  {importingCloudHistory ? t("hist.importing_cloud") : t("hist.import_cloud_full")}
                </button>
              )}
              <button
                type="button"
                onClick={() => void handleImportFleet()}
                className="px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-200 dark:bg-cockpit-card"
              >
                {t("set.fleet_sync")}
              </button>
              <button
                type="button"
                onClick={() => void handleCloudLogout()}
                className="p-1.5 rounded-lg text-red-400 hover:bg-red-500/10"
                title={t("set.cloud_logout")}
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          </div>
        ) : verifyNeeded ? (
          <form onSubmit={(e) => void handleCloudVerify(e)} className="flex flex-wrap gap-2 text-sm">
            <input
              required
              placeholder={t("set.cloud_verify_code")}
              value={verifyCode}
              onChange={(e) => setVerifyCode(e.target.value)}
              className="flex-1 min-w-[180px] px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
            <button type="submit" className="px-4 py-2 rounded-xl bg-bambu-500 text-white text-xs font-semibold">
              {t("set.cloud_verify")}
            </button>
          </form>
        ) : (
          <div className="space-y-2.5">
            <form onSubmit={(e) => void handleCloudLogin(e)} className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-sm">
              <input
                type="email"
                required
                placeholder={t("set.cloud_email")}
                value={cloudEmail}
                onChange={(e) => setCloudEmail(e.target.value)}
                className="px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              />
              <input
                type="password"
                required
                placeholder={t("set.cloud_password")}
                value={cloudPass}
                onChange={(e) => setCloudPass(e.target.value)}
                className="px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              />
              <div className="flex gap-2">
                <select
                  value={cloudRegion}
                  onChange={(e) => setCloudRegion(e.target.value)}
                  className="px-2.5 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border text-xs"
                >
                  <option value="global">{t("work.global")}</option>
                  <option value="china">{t("work.china")}</option>
                </select>
                <button type="submit" className="flex-1 px-4 py-2 rounded-xl bg-bambu-500 text-white text-xs font-semibold">
                  {t("set.cloud_login")}
                </button>
              </div>
            </form>

            <div>
              <button
                type="button"
                onClick={() => setShowManualToken((v) => !v)}
                className="inline-flex items-center gap-1.5 text-xs text-sky-400 hover:underline"
              >
                <KeyRound className="w-3.5 h-3.5" />
                {t("set.cloud_token_toggle")}
              </button>
              {showManualToken && (
                <form onSubmit={(e) => void handleCloudTokenSave(e)} className="mt-2 flex flex-wrap gap-2 text-xs">
                  <input
                    type="password"
                    required
                    placeholder={t("set.cloud_token_placeholder")}
                    value={manualCloudToken}
                    onChange={(e) => setManualCloudToken(e.target.value)}
                    className="flex-1 min-w-[200px] px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono"
                  />
                  <button
                    type="submit"
                    className="px-3.5 py-2 rounded-xl bg-sky-500 hover:bg-sky-600 text-white font-semibold"
                  >
                    {t("set.cloud_token_save")}
                  </button>
                </form>
              )}
            </div>
          </div>
        )}

        <div className="space-y-2 pt-2 border-t border-slate-200 dark:border-cockpit-border">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-semibold text-slate-400">{t("set.fleet_title")}</div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="btn-add-printer"
                onClick={openAddPrinterModal}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400 border border-bambu-500/30"
              >
                <Plus className="w-3 h-3" />
                {t("set.printer_add")}
              </button>
              <button
                type="button"
                data-testid="btn-connection-diagnostic"
                onClick={() => setDiagOpen(true)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-sky-500/15 hover:bg-sky-500/25 text-sky-400 border border-sky-500/30"
              >
                <Activity className="w-3 h-3" />
                {t("set.diag_btn")}
              </button>
              {printers.length > 0 && (
                <button
                  type="button"
                  data-testid="btn-printer-retry"
                  onClick={() => void handleReconnectPrinter()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border hover:border-bambu-500"
                >
                  <RefreshCw className="w-3 h-3" />
                  {t(transportMode === "android_standalone" ? "diag.retryButton" : "set.fleet_reconnect")}
                </button>
              )}
            </div>
          </div>
          {printers.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {printers.map((pr) => (
                <div
                  key={pr.id}
                  data-testid="fleet-printer-card"
                  className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border flex items-center justify-between gap-2 text-xs"
                >
                  <div className="min-w-0">
                    <div className="font-semibold truncate">{pr.name || pr.model}</div>
                    <div className="font-mono text-slate-400 truncate">
                      {pr.model} • {pr.serial_number}
                      {pr.ip_address ? ` • ${pr.ip_address}` : ""}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {pr.is_active ? (
                      <span className="px-2 py-0.5 rounded-full bg-bambu-500/20 text-bambu-400 font-bold">
                        {t("set.fleet_active")}
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={async () => {
                          await apiClient.request(`/api/printers/${pr.id}/activate`, { method: "POST" });
                          await refreshAll(false);
                        }}
                        className="px-2.5 py-1 rounded-lg bg-slate-200 dark:bg-white/10 font-semibold"
                      >
                        {t("set.fleet_activate")}
                      </button>
                    )}
                    <button
                      type="button"
                      data-testid="btn-edit-printer"
                      onClick={() => openEditPrinterModal(pr)}
                      className="p-1.5 rounded-lg text-slate-400 hover:text-bambu-400 hover:bg-bambu-500/10"
                      title={t("set.printer_edit")}
                    >
                      <Edit3 className="w-3.5 h-3.5" />
                    </button>
                    {transportMode !== "android_standalone" && printers.length > 1 && (
                      <button
                        type="button"
                        onClick={() => void handleDeletePrinter(pr.id)}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10"
                        title={t("set.fleet_remove")}
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* PC Pairing (QR on PC, QR Camera Scanner + Connect form on Android) */}
      <section className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-bold text-sm flex items-center gap-2">
            <Wifi className="w-4 h-4 text-sky-400" />
            {t("set.section_pairing")}
          </h2>
          {transportMode === "android_paired" && (
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/15 text-emerald-400">
              {t("set.pair_connected_badge")}
            </span>
          )}
        </div>

        {apiClient.isAndroidEnv() && <button type="button" data-testid="sync-open"
          className="px-3 py-2.5 text-xs font-semibold border rounded-xl border-slate-300 dark:border-cockpit-border"
          onClick={() => useAppStore.setState({ syncCenterOpen: true })}>{t("sync.title")}</button>}
        {transportMode === "pc_local" ? (
          pairInfo ? (
            <div className="flex flex-col sm:flex-row items-center gap-5">
              {pairInfo.qr_data_uri && (
                <img
                  data-testid="pc-pair-qr-img"
                  src={pairInfo.qr_data_uri}
                  alt={t("work.qrAlt")}
                  className="w-40 h-40 rounded-xl bg-white p-2 border border-slate-300 shrink-0"
                />
              )}
              <div className="space-y-2 text-xs flex-1 min-w-0">
                <p className="text-slate-400">{t("set.pair_qr_hint")}</p>
                {pairInfo.lan_url && <div className="font-mono break-all">LAN: {pairInfo.lan_url}</div>}
                {pairInfo.tailscale_url && (
                  <div className="font-mono break-all">Tailscale: {pairInfo.tailscale_url}</div>
                )}
                <div className="flex flex-wrap gap-2 pt-1">
                  <button
                    type="button"
                    data-testid="btn-copy-pair-link"
                    onClick={() => void copyPairValue(pairLink)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border font-semibold"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    {t("set.pair_copy_link")}
                  </button>
                  {copyToken && (
                    <button
                      type="button"
                      data-testid="btn-copy-pair-token"
                      onClick={() => void copyPairValue(copyToken)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border font-semibold"
                    >
                      <KeyRound className="w-3.5 h-3.5" />
                      {t("set.pair_copy_token")}
                    </button>
                  )}
                  <button
                    type="button"
                    data-testid="btn-rotate-pair-qr"
                    disabled={rotatingPair}
                    onClick={() => void handleRotateQr()}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 disabled:opacity-50 text-sky-400 font-semibold"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${rotatingPair ? "animate-spin" : ""}`} />
                    {t("set.pair_rotate")}
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <div className="flex items-center gap-3 text-xs text-slate-400">
              <span>{pairInfoLoading ? t("common.loading") : t("set.pair_qr_hint")}</span>
              <button
                type="button"
                onClick={() => void loadPairInfo()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-500/15 text-sky-400 font-semibold"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                {t("common.refresh")}
              </button>
            </div>
          )
        ) : (
          <div className="space-y-3 text-sm">
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                data-testid="btn-scan-qr"
                onClick={() => setQrScannerOpen(true)}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-bambu-500 hover:bg-bambu-600 text-white text-xs font-semibold shadow-sm"
              >
                <QrCode className="w-4 h-4" />
                {t("set.pair_scan_qr")}
              </button>
              {transportMode === "android_paired" && (
                <button
                  type="button"
                  data-testid="btn-sync-pc-bundle"
                  disabled={syncingPcBundle}
                  onClick={() => void handleSyncPcBundleNow()}
                  className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 disabled:opacity-50 text-emerald-400 border border-emerald-500/30 text-xs font-semibold"
                >
                  <RefreshCw className={`w-4 h-4 ${syncingPcBundle ? "animate-spin" : ""}`} />
                  {t("set.pair_sync_now")}
                </button>
              )}
            </div>

            <div className="flex flex-wrap gap-2">
              <input
                data-testid="input-pair-paste-uri"
                placeholder={t("set.pair_qr_paste_placeholder")}
                value={pastePairUri}
                onChange={(e) => setPastePairUri(e.target.value)}
                className="flex-1 min-w-[200px] px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono text-xs"
              />
              <button
                type="button"
                data-testid="btn-pair-claim-link"
                disabled={!pastePairUri.trim()}
                onClick={async () => {
                  const ok = await claimQrPairing(pastePairUri.trim());
                  if (ok) setPastePairUri("");
                }}
                className="px-3.5 py-2 rounded-xl bg-bambu-500/15 hover:bg-bambu-500/25 disabled:opacity-40 text-bambu-400 border border-bambu-500/30 text-xs font-semibold"
              >
                {t("set.pair_qr_claim_btn")}
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400">{t("set.pair_pc_url")}</span>
                <input
                  data-testid="input-pair-lan-url"
                  placeholder="http://192.168.1.50:8090"
                  value={pcUrl}
                  onChange={(e) => setPcUrl(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono text-xs"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400">{t("set.pair_ts_url")}</span>
                <input
                  data-testid="input-pair-ts-url"
                  placeholder="http://100.x.y.z:8090"
                  value={tsUrl}
                  onChange={(e) => setTsUrl(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono text-xs"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400">{t("set.pair_token")}</span>
                <input
                  data-testid="input-pair-token"
                  placeholder={t("set.pair_token")}
                  value={pcToken}
                  onChange={(e) => setPcToken(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono text-xs"
                />
              </label>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                data-testid="btn-pair-connect"
                onClick={() =>
                  void setPairingAndConnect({ pcBaseUrl: pcUrl, tailscaleUrl: tsUrl, pairToken: pcToken })
                }
                className="px-4 py-2 rounded-xl bg-sky-500/15 hover:bg-sky-500/25 text-sky-400 text-xs font-semibold"
              >
                {t("set.pair_save")}
              </button>
              {(pairing.pcBaseUrl || pairing.tailscaleUrl) && (
                <button
                  type="button"
                  onClick={disconnectPc}
                  className="px-4 py-2 rounded-xl bg-slate-200 dark:bg-cockpit-card text-xs font-medium"
                >
                  {t("set.pair_disconnect")}
                </button>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Remote Client Mode (PC Thin-Client & Android 24/7 Pi/PC Client) */}
      {pi && transportMode !== "android_standalone" && (
        <section data-testid="pi-status" className="rounded-2xl p-4 bg-white dark:bg-cockpit-panel border border-bambu-500/30 space-y-3">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 className="font-bold text-sm">Raspberry Pi · {pi.architecture}</h2>
            <button type="button" className="p-2 text-xs rounded-lg bg-bambu-500/15" onClick={() => void refreshAll(true)}>
              {t("pi.refresh")}
            </button>
          </div>
          <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 text-xs">
            {[[t("pi.uptime"), Math.floor(pi.uptime_seconds / 60) + " min"],
              [t("pi.free"), pi.free_mib + " MiB"], ["SQLite", pi.database_kib + " KiB"]].map(([label, value]) => (
              <div key={label} className="space-y-1">
                <p className="text-slate-500 dark:text-slate-400">{label}</p>
                <strong className="block font-mono">{value}</strong>
              </div>
            ))}
          </div>
          {pi.free_mib < 512 && <p role="alert" className="text-xs text-amber-600">{t("pi.low")}</p>}
          {transportMode === "pc_local" && !apiClient.getDesktopRemoteToken() && (
            <button type="button" className="text-xs underline" onClick={async () => {
              const res = await fetch("/pi/session", {method:"DELETE"});
              if (res.ok) location.reload();
            }}>{t("pi.logout")}</button>
          )}
        </section>
      )}
      <RemoteClientCard />

      {/* Precision Filament Accounting v2 */}
      <section className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-bold text-sm flex items-center gap-2">
            <Scale className="w-4 h-4 text-bambu-500" />
            {t("set.section_accounting")}
          </h2>
          <span
            className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
              isCloudStandalone ? "bg-sky-500/15 text-sky-400" : "bg-emerald-500/15 text-emerald-400"
            }`}
          >
            {isCloudStandalone ? t("set.acc_mode_cloud_skip") : t("set.acc_mode_pc")}
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.acc_waste_pct")}</span>
            <input
              type="number"
              step="0.1"
              value={settings.waste_multiplier_pct}
              onChange={(e) => void updateSettings({ waste_multiplier_pct: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.acc_overhead_g")}</span>
            <input
              type="number"
              step="0.1"
              value={settings.per_print_overhead_g}
              onChange={(e) => void updateSettings({ per_print_overhead_g: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.acc_m983_g")}</span>
            <input
              type="number"
              step="0.05"
              value={settings.m983_flow_cal_overhead_g}
              onChange={(e) => void updateSettings({ m983_flow_cal_overhead_g: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.acc_ams_waste_g")}</span>
            <input
              type="number"
              step="0.05"
              value={settings.ams_change_waste_g}
              onChange={(e) => void updateSettings({ ams_change_waste_g: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
          {(
            [
              { key: "dynamic_gcode_overhead", label: t("set.acc_dynamic_overhead") },
              { key: "use_density_correction", label: t("set.acc_density_corr") },
              { key: "auto_calibrate_waste_factor", label: t("set.acc_auto_ema") },
              { key: "ams_tray_drift_enabled", label: t("set.ams_tray_drift") },
              { key: "per_nozzle_calibration", label: t("set.nozzle_calibration") },
              { key: "ignore_ams_rfid", label: t("set.ignore_rfid") },
              { key: "auto_create_rfid_spools", label: t("set.acc_auto_rfid") },
            ] as const
          ).map((item) => (
            <label
              key={item.key}
              className="flex items-center gap-2.5 p-2.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border cursor-pointer"
            >
              <input
                type="checkbox"
                checked={item.key === "ams_tray_drift_enabled" ? settings.ams_tray_drift_enabled !== false : Boolean(settings[item.key])}
                onChange={(e) => void updateSettings({ [item.key]: e.target.checked })}
                className="accent-bambu-500"
              />
              <span className="font-medium">{item.label}</span>
            </label>
          ))}
        </div>

        {settings.ams_tray_drift_enabled !== false && (() => {
          const entries = Object.entries(settings.ams_tray_drift ?? {});
          return (
            <div className="space-y-2 text-xs rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-slate-500 dark:text-cockpit-muted leading-relaxed">{t("set.ams_tray_drift_hint")}</p>
                {entries.length > 0 && (
                  <button
                    type="button"
                    data-testid="btn-reset-ams-tray-drift"
                    onClick={() => {
                      void updateSettings({ ams_tray_drift_json: "{}", ams_tray_drift: {} });
                      addToast(t("set.ams_tray_drift_reset_done"), "info");
                    }}
                    className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-200 dark:bg-cockpit-panel hover:bg-rose-500/20 hover:text-rose-400 transition-colors"
                  >
                    {t("set.ams_tray_drift_reset")}
                  </button>
                )}
              </div>
              {entries.length === 0 ? (
                <p className="opacity-70">{t("set.ams_tray_drift_empty")}</p>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
                  {entries.map(([key, rec]) => {
                    const parts = key.split(":");
                    const amsNum = Number(parts[1] ?? 0);
                    const slotNum = Number(parts[2] ?? 0);
                    const bayLbl = amsNum >= 128 ? `HT ${amsNum - 127}` : `${String.fromCharCode(65 + Math.max(0, amsNum))}${slotNum + 1}`;
                    return (
                      <div key={key} className="rounded-lg bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border p-2.5 space-y-0.5 font-mono">
                        <div className="flex items-center justify-between">
                          <strong className="font-sans">{bayLbl}</strong>
                          <span className="text-bambu-500 font-semibold">+{rec.recommended_reserve_g} g</span>
                        </div>
                        <div className="text-[11px] text-slate-400">
                          EMA {rec.ema_error_g >= 0 ? "+" : ""}{rec.ema_error_g} g · n={rec.samples}
                          {rec.run_dry_samples > 0 ? ` · dry ${rec.run_dry_g} g (${rec.run_dry_samples})` : ""}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })()}

        {settings.per_nozzle_calibration && <div className="space-y-2 text-xs">
          <p>{t("set.nozzle_hint")}</p>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {["0.2","0.4","0.6","0.8"].map(mm => {
              const profiles = Object.entries(settings.material_waste_factors ?? {}).filter(([key]) => key.endsWith(" @"+mm));
              return <div key={mm} className="rounded-xl bg-slate-50 dark:bg-cockpit-card p-3 space-y-1">
                <strong>Ø {mm} mm</strong>
                {profiles.length ? profiles.map(([key,p]) => <p key={key}>{key.split(" @")[0]} · {p.waste_pct}% ({p.samples})</p>)
                  : <p className="opacity-70">{t("set.nozzle_empty")}</p>}
              </div>;
            })}
          </div>
        </div>}
        <div className="pt-2">
          <button
            type="button"
            data-testid="btn-repair-accounting"
            onClick={() => setRepairOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-400 border border-amber-500/30"
          >
            <Wrench className="w-4 h-4" />
            {t("set.acc_repair_btn")}
          </button>
        </div>
      </section>

      {/* Electricity & G12 Tariffs */}
      <section className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
        <h2 className="font-bold text-sm flex items-center gap-2">
          <Zap className="w-4 h-4 text-amber-400" />
          {t("set.section_energy")}
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.energy_day_rate")}</span>
            <input
              type="number"
              step="0.01"
              value={settings.energy_cost_per_kwh}
              onChange={(e) => void updateSettings({ energy_cost_per_kwh: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.energy_night_rate")}</span>
            <input
              type="number"
              step="0.01"
              value={settings.energy_night_rate_kwh}
              onChange={(e) => void updateSettings({ energy_night_rate_kwh: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.energy_watts")}</span>
            <input
              type="number"
              value={settings.printer_avg_watts}
              onChange={(e) => void updateSettings({ printer_avg_watts: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
        </div>
        <div className="flex flex-wrap gap-4 text-xs pt-1">
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={settings.energy_night_tariff_enabled}
              onChange={(e) => void updateSettings({ energy_night_tariff_enabled: e.target.checked })}
              className="accent-bambu-500"
            />
            {t("set.energy_night_enabled")}
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={settings.energy_g12_midday_enabled}
              onChange={(e) => void updateSettings({ energy_g12_midday_enabled: e.target.checked })}
              className="accent-bambu-500"
            />
            {t("set.energy_g12_midday")}
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={settings.energy_g12_weekend_enabled}
              onChange={(e) => void updateSettings({ energy_g12_weekend_enabled: e.target.checked })}
              className="accent-bambu-500"
            />
            {t("set.energy_g12_weekend")}
          </label>
        </div>
      </section>

      {/* Drying, Maintenance & Alerts */}
      <section className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-3">
        <h2 className="font-bold text-sm flex items-center gap-2">
          <Bell className="w-4 h-4 text-emerald-400" />
          {t("set.section_alerts")}
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.low_spool_g")}</span>
            <input
              type="number"
              value={settings.low_spool_threshold_g}
              onChange={(e) => void updateSettings({ low_spool_threshold_g: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.bed_cooled_c")}</span>
            <input
              type="number"
              value={settings.bed_cooled_temp_c}
              onChange={(e) => void updateSettings({ bed_cooled_temp_c: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.pei_wash_interval")}</span>
            <div className="flex items-center gap-1.5">
              <input
                type="number"
                min={0}
                max={1000}
                data-testid="input-pei-wash-interval"
                value={settings.pei_wash_interval_prints}
                onChange={(e) => void updateSettings({ pei_wash_interval_prints: Number(e.target.value) })}
                className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              />
              <button
                type="button"
                data-testid="btn-pei-wash-reset"
                onClick={() => void updateSettings({ prints_since_pei_wash: 0 })}
                className="px-2.5 py-2 rounded-xl text-[11px] font-semibold shrink-0 bg-sky-500/15 hover:bg-sky-500/25 text-sky-400 border border-sky-500/30"
              >
                {t("set.pei_wash_reset")}
              </button>
            </div>
          </label>
          <label className="flex items-center gap-2.5 pt-4 cursor-pointer">
            <input
              type="checkbox"
              checked={settings.voice_tts_enabled}
              onChange={(e) => void updateSettings({ voice_tts_enabled: e.target.checked })}
              className="accent-bambu-500"
            />
            <span>{t("set.tts")}</span>
          </label>
        </div>

        {/* Quiet Hours */}
        <div className="pt-2 border-t border-slate-200 dark:border-cockpit-border flex flex-wrap items-center gap-3 text-xs">
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              data-testid="chk-quiet-hours"
              checked={Boolean(settings.quiet_hours_enabled)}
              onChange={(e) => void updateSettings({ quiet_hours_enabled: e.target.checked })}
              className="accent-bambu-500"
            />
            <span className="font-medium">{t("set.quiet_hours")}</span>
          </label>
          <label className="inline-flex items-center gap-1.5 text-slate-400">
            <span>{t("set.quiet_start")}</span>
            <input
              type="time"
              data-testid="input-quiet-start"
              value={String(settings.quiet_hours_start || "22:00")}
              onChange={(e) => void updateSettings({ quiet_hours_start: e.target.value })}
              className="px-2.5 py-1 rounded-lg font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border text-slate-900 dark:text-slate-100"
            />
          </label>
          <label className="inline-flex items-center gap-1.5 text-slate-400">
            <span>{t("set.quiet_end")}</span>
            <input
              type="time"
              data-testid="input-quiet-end"
              value={String(settings.quiet_hours_end || "07:00")}
              onChange={(e) => void updateSettings({ quiet_hours_end: e.target.value })}
              className="px-2.5 py-1 rounded-lg font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border text-slate-900 dark:text-slate-100"
            />
          </label>
        </div>

        {isAndroidNativeEnv() && (
          <div
            className="pt-3 border-t border-slate-200 dark:border-cockpit-border space-y-2"
            data-testid="android-native-tools"
          >
            <div className="text-xs font-semibold text-slate-400 flex items-center gap-1.5">
              <Smartphone className="w-3.5 h-3.5 text-bambu-400" />
              {t("set.android_lockbar_title")}
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                data-testid="btn-android-lockbar-preview"
                onClick={() => {
                  const nb = getNativeBridge();
                  if (nb && typeof nb.previewLockScreenBar === "function") {
                    nb.previewLockScreenBar();
                  } else {
                    addToast(t("set.android_lockbar_preview"), "info");
                  }
                }}
                className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400"
              >
                {t("set.android_lockbar_preview")}
              </button>
              <button
                type="button"
                data-testid="btn-android-lockbar-stop"
                onClick={() => {
                  const nb = getNativeBridge();
                  if (nb && typeof nb.stopLockScreenBar === "function") {
                    nb.stopLockScreenBar();
                    addToast(t("set.android_lockbar_stop"), "info");
                  }
                }}
                className="px-3 py-1.5 rounded-xl text-xs font-medium bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              >
                {t("set.android_lockbar_stop")}
              </button>
              <button
                type="button"
                data-testid="btn-android-test-notif"
                onClick={() => {
                  const nb = getNativeBridge();
                  if (nb && typeof nb.notifyUser === "function") {
                    nb.notifyUser("SpoolPilot", `${t("notif.test")} OK`);
                    nb.vibrateShort?.();
                    addToast(t("notif.test"), "success");
                  }
                }}
                className="px-3 py-1.5 rounded-xl text-xs font-medium bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              >
                {t("set.android_test_notif")}
              </button>
              <button
                type="button"
                data-testid="btn-android-open-handy"
                onClick={() => {
                  const nb = getNativeBridge();
                  if (nb && typeof nb.openBambuHandy === "function") {
                    const opened = nb.openBambuHandy();
                    if (!opened) addToast("Bambu Handy", "info");
                  }
                }}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl text-xs font-medium bg-sky-500/15 hover:bg-sky-500/25 text-sky-400"
              >
                <ExternalLink className="w-3.5 h-3.5" />
                {t("set.android_open_handy")}
              </button>
            </div>
          </div>
        )}
      </section>

      {/* Backup, Debug Logs & Updates */}
      <section className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4">
        <h2 className="font-bold text-sm flex items-center gap-2">
          <HardDrive className="w-4 h-4 text-sky-400" />
          {t("set.section_backup")}
        </h2>
        <p className="text-xs leading-relaxed text-slate-500 dark:text-slate-400">{t("restore.private")}</p>

        <input
          ref={backupInputRef}
          data-testid="backup-file"
          type="file"
          accept=".json,application/json"
          className="hidden"
          onChange={(e) => void handleBackupFileSelected(e)}
        />

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => void handleExportBackup()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border"
          >
            <Download className="w-3.5 h-3.5" />
            {t("set.backup_export")}
          </button>

          <button
            type="button"
            onClick={handleImportBackupClick}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border"
          >
            <Upload className="w-3.5 h-3.5" />
            {t("set.backup_import")}
          </button>

          <button
            type="button"
            data-testid="btn-view-debug-logs"
            onClick={() => setLogsOpen(true)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border"
          >
            <FileText className="w-3.5 h-3.5" />
            {t("set.debug_view")}
          </button>

          {clientBuild.channel === "test" || installedChannel === "test" ? (
            <TestUpdates version={clientBuild.version} sha={installedBuildSha} />
          ) : pi && transportMode === "pc_local" ? (
            <div className="space-y-2 text-xs leading-relaxed w-full" data-testid="pi-updates">
              <strong>SpoolPilot {clientBuild.version}{installedBuildSha && " · " + installedBuildSha.slice(0, 7)}</strong>
              <p>{t("pi.manualUpdate")}</p>
              <a className="inline-block font-semibold underline underline-offset-4"
                href={"https://github.com/jakubwichnera87-byte/SpoolPilot/blob/main/docs/" +
                  (settings.language === "pl" ? "RASPBERRY_PI_3B.md" : "RASPBERRY_PI_EN.md")}
                target="_blank" rel="noopener noreferrer">{t("pi.guide")}</a>
            </div>
          ) : <>
          <select
            aria-label={t("set.updater_channel")}
            data-testid="select-update-channel"
            value={updateChannel}
            onChange={(e) => {
              const ch = normalizeUpdateChannel(e.target.value);
              setUpdateChannel(ch);
              setUpdateMsg("");
              setUpdateAvailable(false);
              if (transportMode !== "android_standalone") {
                void updateSettings({ update_channel: ch });
              }
            }}
            className="px-2.5 py-2 rounded-xl text-xs font-semibold bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
          >
            <option value="alpha">Alpha (alpha-latest)</option>
            <option value="stable">{t("work.stable")}</option>
          </select>

          <button
            type="button"
            data-testid="btn-check-updates"
            onClick={() => void handleCheckUpdates()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400 border border-bambu-500/30"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            {t("set.updater_check")}
          </button>

          {(installedBuildSha || installedChannel === "alpha") && (
            <span className="text-[11px] font-mono text-slate-400">
              v{clientBuild.version}-{installedChannel}
              {installedBuildSha ? ` (${installedBuildSha})` : ""}
            </span>
          )}
          </>}

          {transportMode !== "android_standalone" && (
            <button
              type="button"
              disabled={backupBusy}
              onClick={() => void handleRunBackupNow()}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-sky-500/15 hover:bg-sky-500/25 disabled:opacity-50 text-sky-400 border border-sky-500/30"
            >
              <HardDrive className="w-3.5 h-3.5" />
              {t("set.backup_run_now")}
            </button>
          )}

          <label className="inline-flex items-center gap-2 text-xs ml-auto cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(settings.debug_logging)}
              onChange={(e) => void updateSettings({ debug_logging: e.target.checked })}
              className="accent-bambu-500"
            />
            {t("set.debug_logging")}
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs">
          {transportMode !== "android_standalone" && (
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                data-testid="chk-backup-auto"
                checked={Boolean(settings.backup_auto_enabled)}
                onChange={(e) => void updateSettings({ backup_auto_enabled: e.target.checked })}
                className="accent-bambu-500"
              />
              {t("set.backup_auto")}
            </label>
          )}

          {transportMode === "pc_local" && !pi && (
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                data-testid="chk-close-to-tray"
                checked={Boolean(settings.close_to_tray)}
                onChange={(e) => void updateSettings({ close_to_tray: e.target.checked })}
                className="accent-bambu-500"
              />
              {t("set.close_to_tray")}
            </label>
          )}

          {transportMode === "pc_local" && autostart.supported && (
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={autostart.enabled}
                onChange={(e) => void handleToggleAutostart(e.target.checked)}
                className="accent-bambu-500"
              />
              {t("set.autostart_win")}
            </label>
          )}
        </div>

        {updateMsg && (
          <div className="flex flex-wrap items-center gap-3 text-xs font-mono text-bambu-400">
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="w-4 h-4" />
              {updateMsg}
            </span>
            {updateAvailable && transportMode === "pc_local" && !pi && (
              <button
                type="button"
                disabled={installingUpdate}
                onClick={() => void handleInstallWindowsUpdate()}
                className="px-3 py-1 rounded-lg bg-bambu-500 text-white font-sans font-semibold disabled:opacity-50"
              >
                {installingUpdate ? t("common.loading") : t("set.updater_install_now")}
              </button>
            )}
            {updateAvailable && transportMode !== "pc_local" && updateApkUrl && (
              <button
                type="button"
                onClick={() => {
                  const nb = getNativeBridge();
                  if (nb && typeof nb.downloadAndInstallUpdate === "function") {
                    nb.downloadAndInstallUpdate(updateApkUrl);
                  } else {
                    window.open(updateApkUrl, "_blank", "noopener,noreferrer");
                  }
                }}
                className="px-3 py-1 rounded-lg bg-bambu-500 text-white font-sans font-semibold"
              >
                {t("set.updater_install_now")}
              </button>
            )}
          </div>
        )}

        {transportMode !== "android_standalone" && backupsList.length > 0 && (
          <div className="space-y-2 pt-3 border-t border-slate-200 dark:border-cockpit-border">
            <div className="text-xs font-semibold text-slate-400">{t("set.backups_list")}</div>
            <div className="space-y-1.5 max-h-44 overflow-y-auto">
              {backupsList.slice(0, 8).map((bk, idx) => (
                <div
                  key={bk.path || bk.filename || bk.name || idx}
                  className="p-2.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border flex items-center justify-between gap-2 text-xs"
                >
                  <div className="min-w-0">
                    <div className="font-mono font-semibold truncate">{bk.filename || bk.name || bk.path}</div>
                    <div className="text-[11px] font-mono text-slate-400">
                      {bk.size_mb ? `${bk.size_mb} MB` : ""}
                      {bk.created_at || bk.mtime ? ` • ${bk.created_at || bk.mtime}` : ""}
                      {bk.folder_label ? ` • ${bk.folder_label}` : ""}
                    </div>
                  </div>
                  {bk.path && (
                    <button
                      type="button"
                      disabled={backupBusy}
                      onClick={() => void handleRestoreBackup(bk.path!)}
                      className="px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 text-amber-400 font-semibold shrink-0"
                    >
                      {t("set.backup_restore_btn")}
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Built-in Camera QR Scanner Modal (Android & Browser) */}
      <QrScannerModal
        open={qrScannerOpen}
        onClose={() => setQrScannerOpen(false)}
        onDetected={(raw) => void claimQrPairing(raw)}
      />

      {/* Modular Settings Modals */}
      <Modal open={!!manualCopy} onClose={() => setManualCopy("")} title={t("set.pair_copy_manual")}>
        <p className="mb-3 text-sm">{t("set.pair_copy_hint")}</p>
        <textarea readOnly value={manualCopy} rows={4} data-testid="manual-pair-value"
          className="w-full rounded-xl border border-slate-400 bg-transparent p-3 font-mono text-sm break-all"
          aria-label={t("set.pair_copy_manual")} onFocus={e => e.currentTarget.select()}
          onClick={e => e.currentTarget.select()} />
      </Modal>
      <RepairAccountingModal open={repairOpen} onClose={() => setRepairOpen(false)} />
      <DebugLogsModal open={logsOpen} onClose={() => setLogsOpen(false)} />
      <PrinterBindModal
        open={printerModalOpen}
        editingPrinter={editingPrinter}
        onClose={() => setPrinterModalOpen(false)}
      />
      <ConnectionDiagnosticModal open={diagOpen} onClose={() => setDiagOpen(false)} />
    </div>
  );
};
