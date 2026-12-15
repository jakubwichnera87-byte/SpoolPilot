import React, { useEffect, useRef, useState } from "react";
import {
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
import { getNativeBridge, isAndroidNativeEnv } from "../platform/androidBridge";
import { Modal } from "../components/Modal";
import { QrScannerModal } from "../components/QrScannerModal";
import { buildLocalRepairPreview, type HistoricalPrintUsageInput } from "../standalone/repairLocal";
import type { Language, PrinterConfig, RepairPreviewResponse, ThemeMode } from "../types/domain";

interface PairInfoResponse {
  lan_url?: string;
  tailscale_url?: string;
  pair_url?: string;
  pair_deep_link?: string;
  qr_data_uri?: string;
  token?: string;
}

interface DebugLogsResponse {
  entries?: Array<{ ts?: string; level?: string; logger?: string; message?: string }>;
  debug_logging?: boolean;
}

export const SettingsScreen: React.FC = () => {
  const t = useAppStore((s) => s.t);
  const settings = useAppStore((s) => s.settings);
  const dashboard = useAppStore((s) => s.dashboard);
  const spools = useAppStore((s) => s.spools);
  const prints = useAppStore((s) => s.prints);
  const catalogColors = useAppStore((s) => s.catalogColors);
  const transportMode = useAppStore((s) => s.transportMode);
  const pairing = useAppStore((s) => s.pairing);
  const qrScannerOpen = useAppStore((s) => s.qrScannerOpen);
  const importingCloudHistory = useAppStore((s) => s.importingCloudHistory);
  const setQrScannerOpen = useAppStore((s) => s.setQrScannerOpen);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const setPairingAndConnect = useAppStore((s) => s.setPairingAndConnect);
  const claimQrPairing = useAppStore((s) => s.claimQrPairing);
  const importFullCloudHistory = useAppStore((s) => s.importFullCloudHistory);
  const applyLocalRepair = useAppStore((s) => s.applyLocalRepair);
  const applyLocalPrinterSave = useAppStore((s) => s.applyLocalPrinterSave);
  const hydrateFromBundle = useAppStore((s) => s.hydrateFromBundle);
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

  // Add / Edit Printer Binding Modal
  const [printerModalOpen, setPrinterModalOpen] = useState(false);
  const [editingPrinterId, setEditingPrinterId] = useState<number | null>(null);
  const [printerForm, setPrinterForm] = useState({
    name: "",
    model: "A1 Mini",
    serial_number: "",
    ip_address: "",
    access_code: "",
    ams_type: "ams_lite",
    ams_count: 1,
  });
  const [printerTesting, setPrinterTesting] = useState(false);
  const [printerTestResult, setPrinterTestResult] = useState<{ ok: boolean; msg: string } | null>(null);
  const [cloudDevices, setCloudDevices] = useState<
    Array<{ dev_id?: string; name?: string; dev_product_name?: string; dev_model_name?: string; dev_access_code?: string; online?: boolean }>
  >([]);
  const [loadingCloudDevices, setLoadingCloudDevices] = useState(false);

  // Pairing
  const [pcUrl, setPcUrl] = useState(pairing.pcBaseUrl);
  const [tsUrl, setTsUrl] = useState(pairing.tailscaleUrl || "");
  const [pcToken, setPcToken] = useState(pairing.pairToken);
  const [pairInfo, setPairInfo] = useState<PairInfoResponse | null>(null);
  const [rotatingPair, setRotatingPair] = useState(false);

  // Repair Before/After Modal
  const [repairOpen, setRepairOpen] = useState(false);
  const [repairPreview, setRepairPreview] = useState<RepairPreviewResponse | null>(null);
  const [repairBusy, setRepairBusy] = useState(false);

  // Debug Logs Modal
  const [logsOpen, setLogsOpen] = useState(false);
  const [debugLogs, setDebugLogs] = useState<DebugLogsResponse | null>(null);

  // Updater status, SQLite backups overview & Windows autostart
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
      apiClient
        .request<PairInfoResponse>("/api/mobile/pair-info")
        .then(setPairInfo)
        .catch(() => {
          // ignore
        });
      apiClient
        .request<{ supported?: boolean; enabled?: boolean }>("/api/desktop/autostart")
        .then((r) => setAutostart({ supported: Boolean(r.supported), enabled: Boolean(r.enabled) }))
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

  const handleCopyPairLink = async () => {
    const link = pairInfo?.pair_deep_link || pairInfo?.pair_url || "";
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link);
      addToast(t("gcode.copied"), "success");
    } catch {
      addToast(link, "info");
    }
  };

  const handleCloudLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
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
        addToast(res.message || "Enter verification code sent to email", "info");
      } else if (res.status === "error" || res.ok === false) {
        addToast(res.error || res.message || t("common.error"), "error");
      } else {
        setCloudPass("");
        setVerifyNeeded(false);
        setTfaKey("");
        addToast(t("common.saved"), "success");
        await refreshAll(false);
      }
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleCloudVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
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
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleCloudTokenSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualCloudToken.trim()) return;
    try {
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
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleReconnectPrinter = async () => {
    try {
      await apiClient.request("/api/printer/reconnect", { method: "POST", body: {} });
      addToast(t("set.fleet_reconnect"), "success");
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
    setEditingPrinterId(null);
    setPrinterForm({
      name: "",
      model: "A1 Mini",
      serial_number: "",
      ip_address: "",
      access_code: "",
      ams_type: "ams_lite",
      ams_count: 1,
    });
    setPrinterTestResult(null);
    setPrinterModalOpen(true);
    if (transportMode !== "android_standalone") {
      void loadCloudDevices();
    }
  };

  const openEditPrinterModal = (pr: PrinterConfig) => {
    setEditingPrinterId(pr.id);
    setPrinterForm({
      name: pr.name || "",
      model: pr.model || "A1 Mini",
      serial_number: pr.serial_number || "",
      ip_address: pr.ip_address || "",
      access_code: pr.access_code || "",
      ams_type: pr.ams_type || "ams_lite",
      ams_count: Number(pr.ams_count ?? 1),
    });
    setPrinterTestResult(null);
    setPrinterModalOpen(true);
  };

  const loadCloudDevices = async () => {
    setLoadingCloudDevices(true);
    try {
      const res = await apiClient.request<{
        devices?: Array<{
          dev_id?: string;
          name?: string;
          dev_product_name?: string;
          dev_model_name?: string;
          dev_access_code?: string;
          online?: boolean;
        }>;
      }>("/api/cloud/devices");
      setCloudDevices(Array.isArray(res.devices) ? res.devices : []);
    } catch {
      setCloudDevices([]);
    } finally {
      setLoadingCloudDevices(false);
    }
  };

  const handleTestPrinterConnection = async () => {
    if (transportMode === "android_standalone") return;
    setPrinterTesting(true);
    setPrinterTestResult(null);
    try {
      const res = await apiClient.request<{ ok?: boolean; message?: string; detail?: string }>(
        "/api/printers/test-connection",
        {
          method: "POST",
          body: {
            printer_id: editingPrinterId ?? undefined,
            driver_type: "bambu",
            model: printerForm.model,
            serial_number: printerForm.serial_number.trim(),
            ip_address: printerForm.ip_address.trim(),
            access_code: printerForm.access_code.trim(),
          },
        },
      );
      setPrinterTestResult({
        ok: Boolean(res.ok),
        msg: res.message || res.detail || (res.ok ? "OK" : t("common.error")),
      });
    } catch (err) {
      setPrinterTestResult({
        ok: false,
        msg: err instanceof Error ? err.message : t("common.error"),
      });
    } finally {
      setPrinterTesting(false);
    }
  };

  const handleSavePrinter = async (e: React.FormEvent) => {
    e.preventDefault();
    const sn = printerForm.serial_number.trim();
    if (!sn) {
      addToast(t("set.printer_serial"), "error");
      return;
    }
    try {
      if (transportMode === "android_standalone") {
        applyLocalPrinterSave({
          id: editingPrinterId ?? undefined,
          name: printerForm.name.trim() || `Bambu Lab ${printerForm.model}`,
          model: printerForm.model,
          serial_number: sn,
          ip_address: printerForm.ip_address.trim(),
          access_code: printerForm.access_code.trim(),
          ams_type: printerForm.ams_type,
          ams_count: Number(printerForm.ams_count || 1),
        });
        setPrinterModalOpen(false);
        addToast(t("common.saved"), "success");
        return;
      }

      if (editingPrinterId !== null) {
        await apiClient.request(`/api/printers/${editingPrinterId}`, {
          method: "PATCH",
          body: {
            name: printerForm.name.trim() || `Bambu Lab ${printerForm.model}`,
            model: printerForm.model,
            serial_number: sn,
            ip_address: printerForm.ip_address.trim(),
            ...(printerForm.access_code.trim() ? { access_code: printerForm.access_code.trim() } : {}),
            ams_type: printerForm.ams_type,
            ams_count: Number(printerForm.ams_count || 1),
          },
        });
      } else {
        await apiClient.request("/api/printers", {
          method: "POST",
          body: {
            driver_type: "bambu",
            name: printerForm.name.trim() || `Bambu Lab ${printerForm.model}`,
            model: printerForm.model,
            serial_number: sn,
            ip_address: printerForm.ip_address.trim(),
            access_code: printerForm.access_code.trim(),
            ams_type: printerForm.ams_type,
            ams_count: Number(printerForm.ams_count || 1),
            set_active: true,
          },
        });
      }
      setPrinterModalOpen(false);
      addToast(t("common.saved"), "success");
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleCloudLogout = async () => {
    try {
      await apiClient.request("/api/cloud/logout", { method: "POST", body: {} });
      addToast(t("common.saved"), "info");
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleCloudSync = async () => {
    try {
      await apiClient.request("/api/cloud/sync", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleImportFleet = async () => {
    try {
      await apiClient.request("/api/printers/sync-cloud", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const openRepairPreview = async () => {
    setRepairOpen(true);
    setRepairBusy(true);
    try {
      if (transportMode === "android_standalone") {
        const printsBySpoolId: Record<number, HistoricalPrintUsageInput[]> = {};
        const wastePct = Number(settings.filament_waste_pct ?? 2.0);
        const overheadG = Number(settings.per_print_overhead_g ?? 1.5);
        for (const p of prints) {
          if (Array.isArray(p.slot_breakdown) && p.slot_breakdown.length > 0) {
            for (const sb of p.slot_breakdown) {
              const sid = Number(sb.spool_id || 0);
              if (!sid) continue;
              const oldG = Math.max(0, Number(sb.grams || 0));
              const baseG = Math.max(0, Number(sb.breakdown?.base_slicer_g ?? sb.raw_grams ?? oldG));
              if (oldG <= 0 && baseG <= 0) continue;
              if (!printsBySpoolId[sid]) printsBySpoolId[sid] = [];
              printsBySpoolId[sid].push({
                id: p.id,
                base_slicer_g: baseG,
                old_deducted_g: oldG,
                overhead_g: overheadG,
                waste_pct: wastePct,
              });
            }
          } else if (p.spool_id) {
            const sid = Number(p.spool_id);
            const oldG = Math.max(0, Number(p.filament_grams || 0));
            if (sid > 0 && oldG > 0) {
              if (!printsBySpoolId[sid]) printsBySpoolId[sid] = [];
              printsBySpoolId[sid].push({
                id: p.id,
                base_slicer_g: oldG,
                old_deducted_g: oldG,
                overhead_g: overheadG,
                waste_pct: wastePct,
              });
            }
          }
        }
        const localRes = buildLocalRepairPreview(spools, printsBySpoolId, catalogColors);
        setRepairPreview(localRes);
        return;
      }
      const res = await apiClient.request<RepairPreviewResponse>("/api/accounting/repair-preview");
      setRepairPreview(res);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setRepairBusy(false);
    }
  };

  const applyRepair = async () => {
    setRepairBusy(true);
    try {
      if (transportMode === "android_standalone") {
        if (repairPreview) {
          applyLocalRepair(repairPreview);
        }
        addToast(t("common.saved"), "success");
        setRepairOpen(false);
        return;
      }
      await apiClient.request("/api/accounting/repair-apply", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      setRepairOpen(false);
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    } finally {
      setRepairBusy(false);
    }
  };

  const openDebugLogs = async () => {
    setLogsOpen(true);
    if (transportMode === "android_standalone") {
      const st = useAppStore.getState();
      const nb = getNativeBridge();
      const mqttDiag = nb && typeof nb.getMqttDiagnostic === "function" ? nb.getMqttDiagnostic() : "N/A";
      const netMode = nb && typeof nb.getNetworkMode === "function" ? nb.getNetworkMode() : "web";
      const appVer = nb && typeof nb.getAppVersion === "function" ? nb.getAppVersion() : "10.0.1";
      const ts = new Date().toISOString().slice(0, 19);
      setDebugLogs({
        debug_logging: Boolean(st.settings.debug_logging),
        entries: [
          { ts, level: "INFO", logger: "android", message: `App v${appVer} | mode=${st.transportMode} | net=${netMode}` },
          { ts, level: "INFO", logger: "pairing", message: `LAN=${st.pairing.pcBaseUrl || "(none)"} | Tailscale=${st.pairing.tailscaleUrl || "(none)"}` },
          { ts, level: "INFO", logger: "mqtt", message: `online=${st.live.online} | state=${st.live.gcode_state} | diag=${mqttDiag}` },
          { ts, level: "INFO", logger: "store", message: `spools=${st.spools.length} | prints=${st.prints.length} | pendingOps=${st.pendingOpsCount}` },
          { ts, level: "INFO", logger: "cloud", message: `authenticated=${Boolean(st.cloudSession?.authenticated)} | region=${st.cloudSession?.region || st.settings.bambu_cloud_region}` },
        ],
      });
      return;
    }
    try {
      const res = await apiClient.request<DebugLogsResponse>("/api/debug/logs?limit=200");
      setDebugLogs(res);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const clearDebugLogs = async () => {
    if (transportMode === "android_standalone") {
      setDebugLogs({ entries: [], debug_logging: Boolean(settings.debug_logging) });
      return;
    }
    try {
      await apiClient.request("/api/debug/logs/clear", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await openDebugLogs();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleDownloadDebugLogs = async () => {
    try {
      let text = "";
      if (transportMode === "android_standalone") {
        text = (debugLogs?.entries || [])
          .map((e) => `${e.ts || ""} [${e.level || "INFO"}] ${e.logger || ""}: ${e.message || ""}`)
          .join("\n");
      } else {
        const headers: Record<string, string> = {};
        if (transportMode === "android_paired" && pairing.pairToken) {
          headers.Authorization = `Bearer ${pairing.pairToken}`;
        }
        const resp = await fetch(apiClient.resolveUrl("/api/debug/logs/download"), { headers });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        text = await resp.text();
      }
      const fname = `SpoolPilot_Debug_${new Date().toISOString().slice(0, 10)}.txt`;
      const nb = getNativeBridge();
      if (nb && typeof nb.saveExportViaSafPicker === "function") {
        nb.saveExportViaSafPicker(fname, "text/plain", text);
        return;
      }
      const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      a.click();
      URL.revokeObjectURL(url);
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
            spools: st.spools,
            archived_spools: st.archivedSpools,
            prints: st.prints,
            slots: st.slots,
            maintenance_items: st.maintenance,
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
      const fname = `SpoolPilot_Backup_${new Date().toISOString().slice(0, 10)}.json`;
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
      const text = await file.text();
      const parsed = JSON.parse(text) as Record<string, unknown>;
      if (transportMode === "android_standalone") {
        hydrateFromBundle(parsed, { persist: true, startMqtt: true });
        addToast(t("common.saved"), "success");
      } else {
        await apiClient.request("/api/backup/import", { method: "POST", body: parsed });
        addToast(t("common.saved"), "success");
        await refreshAll(false);
      }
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
      await refreshAll(false);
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
    try {
      if (transportMode === "android_standalone") {
        const res = await apiClient.requestAbsolute<{
          tag_name?: string;
          assets?: Array<{ name?: string; browser_download_url?: string }>;
        }>("https://api.github.com/repos/jakubwichnera87-byte/SpoolPilot/releases/tags/alpha-latest", {
          method: "GET",
          timeoutMs: 12000,
        });
        const apkAsset = (res.assets || []).find((a) => String(a.name || "").toLowerCase().endsWith(".apk"));
        if (apkAsset?.browser_download_url) {
          setUpdateAvailable(true);
          setUpdateApkUrl(apkAsset.browser_download_url);
          setUpdateMsg(`${t("set.updater_available")}: ${res.tag_name || "alpha-latest"}`);
        } else {
          setUpdateAvailable(false);
          setUpdateMsg(`${t("set.updater_uptodate")} (v10.0.1)`);
        }
        return;
      }
      const res = await apiClient.request<{
        update_available?: boolean;
        latest_version?: string;
        current_version?: string;
        apk_download_url?: string;
        download_url?: string;
      }>("/api/updater/check?force=true");
      if (res.update_available) {
        setUpdateAvailable(true);
        setUpdateApkUrl(String(res.apk_download_url || ""));
        setUpdateMsg(`${t("set.updater_available")}: v${res.latest_version}`);
      } else {
        setUpdateAvailable(false);
        setUpdateApkUrl("");
        setUpdateMsg(`${t("set.updater_uptodate")} (v${res.current_version || "10.0.1"})`);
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
        { method: "POST", body: {}, timeoutMs: 60000 },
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
                  <option value="global">Global</option>
                  <option value="china">China</option>
                </select>
                <button type="submit" className="flex-1 px-4 py-2 rounded-xl bg-bambu-500 text-white text-xs font-semibold">
                  {t("set.cloud_login")}
                </button>
              </div>
            </form>

            {transportMode !== "android_standalone" && (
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
            )}
          </div>
        )}

        <div className="space-y-2 pt-2 border-t border-slate-200 dark:border-cockpit-border">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-semibold text-slate-400">{t("set.fleet_title")}</div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                data-testid="btn-add-printer"
                onClick={openAddPrinterModal}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400 border border-bambu-500/30"
              >
                <Plus className="w-3 h-3" />
                {t("set.printer_add")}
              </button>
              {transportMode !== "android_standalone" && printers.length > 0 && (
                <button
                  type="button"
                  onClick={() => void handleReconnectPrinter()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border hover:border-bambu-500"
                >
                  <RefreshCw className="w-3 h-3" />
                  {t("set.fleet_reconnect")}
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

        {transportMode === "pc_local" && pairInfo ? (
          <div className="flex flex-col sm:flex-row items-center gap-5">
            {pairInfo.qr_data_uri && (
              <img
                data-testid="pc-pair-qr-img"
                src={pairInfo.qr_data_uri}
                alt="Mobile Pair QR"
                className="w-40 h-40 rounded-xl bg-white p-2 border border-slate-300 shrink-0"
              />
            )}
            <div className="space-y-2 text-xs flex-1">
              <p className="text-slate-400">{t("set.pair_qr_hint")}</p>
              {pairInfo.lan_url && <div className="font-mono">LAN: {pairInfo.lan_url}</div>}
              {pairInfo.tailscale_url && <div className="font-mono">Tailscale: {pairInfo.tailscale_url}</div>}
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  type="button"
                  data-testid="btn-copy-pair-link"
                  onClick={() => void handleCopyPairLink()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border font-semibold"
                >
                  <Copy className="w-3.5 h-3.5" />
                  {t("set.pair_copy_link")}
                </button>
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
              { key: "auto_create_rfid_spools", label: t("set.acc_auto_rfid") },
            ] as const
          ).map((item) => (
            <label
              key={item.key}
              className="flex items-center gap-2.5 p-2.5 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border cursor-pointer"
            >
              <input
                type="checkbox"
                checked={Boolean(settings[item.key])}
                onChange={(e) => void updateSettings({ [item.key]: e.target.checked })}
                className="accent-bambu-500"
              />
              <span className="font-medium">{item.label}</span>
            </label>
          ))}
        </div>

        <div className="pt-2">
          <button
            type="button"
            data-testid="btn-repair-accounting"
            onClick={() => void openRepairPreview()}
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

        <input
          ref={backupInputRef}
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
            onClick={() => void openDebugLogs()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border"
          >
            <FileText className="w-3.5 h-3.5" />
            {t("set.debug_view")}
          </button>

          <button
            type="button"
            onClick={() => void handleCheckUpdates()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400 border border-bambu-500/30"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            {t("set.updater_check")}
          </button>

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

          {transportMode === "pc_local" && (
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
            {updateAvailable && transportMode === "pc_local" && (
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

      {/* Repair Before/After Modal */}
      <Modal open={repairOpen} title={t("set.repair_title")} onClose={() => setRepairOpen(false)} maxWidthClass="max-w-2xl">
        {repairBusy && !repairPreview ? (
          <div className="py-8 text-center text-sm text-slate-400">{t("common.loading")}</div>
        ) : !repairPreview || (repairPreview.affected_spools || []).length === 0 ? (
          <div className="py-8 text-center text-sm text-emerald-400">{t("set.repair_none")}</div>
        ) : (
          <div className="space-y-4">
            <div className="p-3 rounded-xl bg-bambu-500/10 border border-bambu-500/30 text-xs font-mono flex justify-between">
              <span>
                {t("set.repair_restored")}: <strong>+{repairPreview.total_recovered_g ?? 0} g</strong>
              </span>
              <span>
                Colors fixed: <strong>{repairPreview.color_fixes_count ?? 0}</strong>
              </span>
            </div>
            <div className="space-y-2 max-h-72 overflow-y-auto">
              {(repairPreview.affected_spools || []).map((sp) => {
                const cBefore = sp.color_before || sp.old_color_name || "";
                const cAfter = sp.color_after || sp.new_color_name || "";
                const hasColorFix = Boolean(cAfter && cBefore && cAfter !== cBefore);
                const remBefore = sp.before_remaining_g ?? sp.old_remaining_g ?? 0;
                const remAfter = sp.after_remaining_g ?? sp.new_remaining_g ?? 0;
                const rec = sp.recovered_g ?? sp.delta_g ?? 0;
                return (
                  <div
                    key={sp.spool_id}
                    className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border text-xs space-y-1"
                  >
                    <div className="font-semibold">
                      #{sp.spool_id} {sp.name || sp.spool_name}
                      {hasColorFix && (
                        <span className="ml-2 text-bambu-400">
                          ({cBefore} → {cAfter})
                        </span>
                      )}
                    </div>
                    <div className="font-mono text-slate-400">
                      {remBefore} g → <strong className="text-bambu-400">{remAfter} g</strong> (+{rec} g)
                    </div>
                  </div>
                );
              })}
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRepairOpen(false)}
                className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card"
              >
                {t("common.cancel")}
              </button>
              <button
                type="button"
                disabled={repairBusy}
                onClick={() => void applyRepair()}
                className="px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 text-white"
              >
                {t("set.repair_apply")}
              </button>
            </div>
          </div>
        )}
      </Modal>

      {/* Debug Logs Modal */}
      <Modal open={logsOpen} title={t("set.debug_view")} onClose={() => setLogsOpen(false)} maxWidthClass="max-w-3xl">
        <div className="space-y-3">
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => void clearDebugLogs()}
              className="px-3 py-1.5 rounded-lg text-xs bg-slate-200 dark:bg-cockpit-card"
            >
              {t("set.debug_clear")}
            </button>
            <button
              type="button"
              onClick={() => void handleDownloadDebugLogs()}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-bambu-500 text-white"
            >
              {t("set.debug_download")}
            </button>
          </div>
          <pre className="p-3 rounded-xl bg-slate-950 text-slate-200 text-[11px] font-mono overflow-auto max-h-96 whitespace-pre-wrap">
            {(debugLogs?.entries || [])
              .map((e) => `${e.ts || ""} [${e.level || "INFO"}] ${e.logger || ""}: ${e.message || ""}`)
              .join("\n") || "No debug log entries yet."}
          </pre>
        </div>
      </Modal>

      {/* Add / Edit Bambu Lab Printer Binding Modal */}
      <Modal
        open={printerModalOpen}
        title={editingPrinterId !== null ? t("set.printer_modal_edit") : t("set.printer_modal_add")}
        onClose={() => setPrinterModalOpen(false)}
        maxWidthClass="max-w-xl"
      >
        <form onSubmit={(e) => void handleSavePrinter(e)} className="space-y-3.5 text-xs" data-testid="modal-printer-bind">
          {transportMode !== "android_standalone" && editingPrinterId === null && (
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-500 dark:text-slate-300">{t("set.printer_cloud_devices")}</span>
                <button
                  type="button"
                  disabled={loadingCloudDevices}
                  onClick={() => void loadCloudDevices()}
                  className="px-2 py-0.5 rounded-lg text-[11px] font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400"
                >
                  {loadingCloudDevices ? t("common.loading") : t("common.refresh")}
                </button>
              </div>
              {cloudDevices.length > 0 ? (
                <div className="flex flex-wrap gap-1.5">
                  {cloudDevices.map((dev, idx) => (
                    <button
                      key={dev.dev_id || idx}
                      type="button"
                      onClick={() => {
                        const modelName = dev.dev_product_name || dev.dev_model_name || "A1 Mini";
                        setPrinterForm((prev) => ({
                          ...prev,
                          name: dev.name || prev.name || `Bambu Lab ${modelName}`,
                          model: modelName,
                          serial_number: dev.dev_id || prev.serial_number,
                          access_code: dev.dev_access_code || prev.access_code,
                        }));
                      }}
                      className="px-2.5 py-1 rounded-lg text-[11px] font-mono bg-white dark:bg-cockpit-panel border border-bambu-500/40 hover:bg-bambu-500/15 text-slate-700 dark:text-slate-200"
                    >
                      {dev.name || dev.dev_product_name || "Bambu"} ({dev.dev_id})
                    </button>
                  ))}
                </div>
              ) : (
                <div className="text-[11px] text-slate-400">{t("set.printer_no_cloud_devices")}</div>
              )}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-slate-400">{t("set.printer_name")}</span>
              <input
                type="text"
                data-testid="input-printer-name"
                value={printerForm.name}
                onChange={(e) => setPrinterForm((p) => ({ ...p, name: e.target.value }))}
                placeholder="Bambu Lab A1 Mini"
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400">{t("set.printer_model")}</span>
              <select
                data-testid="select-printer-model"
                value={printerForm.model}
                onChange={(e) => setPrinterForm((p) => ({ ...p, model: e.target.value }))}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              >
                {["A1 Mini", "A1", "P1S", "P1P", "X1 Carbon", "X1E", "H2D", "H2S"].map((mdl) => (
                  <option key={mdl} value={mdl}>
                    {mdl}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <label className="block space-y-1">
            <span className="text-slate-400">{t("set.printer_serial")} *</span>
            <input
              type="text"
              required
              data-testid="input-printer-serial"
              value={printerForm.serial_number}
              onChange={(e) => setPrinterForm((p) => ({ ...p, serial_number: e.target.value }))}
              placeholder="0309CA4C0501234"
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-slate-400">{t("set.printer_ip")}</span>
              <input
                type="text"
                data-testid="input-printer-ip"
                value={printerForm.ip_address}
                onChange={(e) => setPrinterForm((p) => ({ ...p, ip_address: e.target.value }))}
                placeholder="192.168.1.50"
                className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400">{t("set.printer_access_code")}</span>
              <input
                type="text"
                data-testid="input-printer-access-code"
                value={printerForm.access_code}
                onChange={(e) => setPrinterForm((p) => ({ ...p, access_code: e.target.value }))}
                placeholder="12345678"
                className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              />
            </label>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-slate-400">{t("set.printer_ams_type")}</span>
              <select
                data-testid="select-printer-ams-type"
                value={printerForm.ams_type}
                onChange={(e) => setPrinterForm((p) => ({ ...p, ams_type: e.target.value }))}
                className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              >
                <option value="ams_lite">AMS Lite (4 slots)</option>
                <option value="ams_std">AMS Standard (4–16 slots)</option>
                <option value="ams_2_pro">AMS 2 Pro / HT</option>
                <option value="none">No AMS (External only)</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-slate-400">{t("set.printer_ams_count")}</span>
              <input
                type="number"
                min={0}
                max={4}
                data-testid="input-printer-ams-count"
                value={printerForm.ams_count}
                onChange={(e) => setPrinterForm((p) => ({ ...p, ams_count: Number(e.target.value) }))}
                className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
              />
            </label>
          </div>

          {printerTestResult && (
            <div
              data-testid="printer-test-result"
              className={`p-2.5 rounded-xl font-mono text-[11px] border ${
                printerTestResult.ok
                  ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-400"
                  : "bg-amber-500/10 border-amber-500/30 text-amber-400"
              }`}
            >
              {printerTestResult.msg}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
            {transportMode !== "android_standalone" ? (
              <button
                type="button"
                data-testid="btn-test-printer-connection"
                disabled={printerTesting}
                onClick={() => void handleTestPrinterConnection()}
                className="px-3.5 py-2 rounded-xl text-xs font-semibold bg-sky-500/15 hover:bg-sky-500/25 disabled:opacity-50 text-sky-400 border border-sky-500/30"
              >
                {printerTesting ? t("common.loading") : t("set.printer_test_conn")}
              </button>
            ) : (
              <span />
            )}

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setPrinterModalOpen(false)}
                className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card"
              >
                {t("common.cancel")}
              </button>
              <button
                type="submit"
                data-testid="btn-save-printer"
                className="px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 hover:bg-bambu-600 text-white"
              >
                {t("common.save")}
              </button>
            </div>
          </div>
        </form>
      </Modal>
    </div>
  );
};
