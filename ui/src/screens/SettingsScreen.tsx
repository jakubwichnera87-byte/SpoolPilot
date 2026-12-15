import React, { useEffect, useState } from "react";
import {
  Cloud,
  Wifi,
  Scale,
  Zap,
  Bell,
  HardDrive,
  QrCode,
  Wrench,
  FileText,
  Download,
  RefreshCw,
  LogOut,
  CheckCircle2,
} from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import { apiClient } from "../platform/transport";
import { getNativeBridge } from "../platform/androidBridge";
import { Modal } from "../components/Modal";
import type { Language, RepairPreviewResponse, ThemeMode } from "../types/domain";

interface PairInfoResponse {
  lan_url?: string;
  tailscale_url?: string;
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
  const transportMode = useAppStore((s) => s.transportMode);
  const pairing = useAppStore((s) => s.pairing);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const setPairingAndConnect = useAppStore((s) => s.setPairingAndConnect);
  const disconnectPc = useAppStore((s) => s.disconnectPc);
  const refreshAll = useAppStore((s) => s.refreshAll);
  const addToast = useAppStore((s) => s.addToast);

  // Cloud auth form
  const [cloudEmail, setCloudEmail] = useState("");
  const [cloudPass, setCloudPass] = useState("");
  const [cloudRegion, setCloudRegion] = useState(settings.bambu_cloud_region || "global");
  const [verifyNeeded, setVerifyNeeded] = useState(false);
  const [verifyCode, setVerifyCode] = useState("");

  // Pairing
  const [pcUrl, setPcUrl] = useState(pairing.pcBaseUrl);
  const [pcToken, setPcToken] = useState(pairing.pairToken);
  const [pairInfo, setPairInfo] = useState<PairInfoResponse | null>(null);

  // Repair Before/After Modal
  const [repairOpen, setRepairOpen] = useState(false);
  const [repairPreview, setRepairPreview] = useState<RepairPreviewResponse | null>(null);
  const [repairBusy, setRepairBusy] = useState(false);

  // Debug Logs Modal
  const [logsOpen, setLogsOpen] = useState(false);
  const [debugLogs, setDebugLogs] = useState<DebugLogsResponse | null>(null);

  // Updater status
  const [updateMsg, setUpdateMsg] = useState<string>("");

  useEffect(() => {
    if (transportMode === "pc_local") {
      apiClient
        .request<PairInfoResponse>("/api/mobile/pair-info")
        .then(setPairInfo)
        .catch(() => {
          // ignore
        });
    }
  }, [transportMode]);

  const handleCloudLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await apiClient.request<{ ok?: boolean; needs_code?: boolean; needs_verification?: boolean; message?: string }>(
        "/api/cloud/login",
        {
          method: "POST",
          body: { email: cloudEmail.trim(), password: cloudPass, region: cloudRegion },
        },
      );
      if (res.needs_code || res.needs_verification) {
        setVerifyNeeded(true);
        addToast(res.message || "Enter verification code sent to email", "info");
      } else {
        setCloudPass("");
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
      await apiClient.request("/api/cloud/verify", {
        method: "POST",
        body: { email: cloudEmail.trim(), code: verifyCode.trim(), region: cloudRegion },
      });
      setVerifyNeeded(false);
      setVerifyCode("");
      setCloudPass("");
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
    try {
      const res = await apiClient.request<DebugLogsResponse>("/api/debug/logs?limit=200");
      setDebugLogs(res);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const clearDebugLogs = async () => {
    try {
      await apiClient.request("/api/debug/logs/clear", { method: "POST", body: {} });
      addToast(t("common.saved"), "success");
      await openDebugLogs();
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const handleExportBackup = async () => {
    try {
      const bundle = await apiClient.request<Record<string, unknown>>("/api/backup/export-json");
      const json = JSON.stringify(bundle, null, 2);
      const fname = `SpoolPilot_Backup_${new Date().toISOString().slice(0, 10)}.json`;
      const nb = getNativeBridge();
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

  const handleCheckUpdates = async () => {
    try {
      const res = await apiClient.request<{ update_available?: boolean; latest_version?: string; current_version?: string }>(
        "/api/updater/check?force=true",
      );
      if (res.update_available) {
        setUpdateMsg(`${t("set.updater_available")}: v${res.latest_version}`);
      } else {
        setUpdateMsg(`${t("set.updater_uptodate")} (v${res.current_version || "10.0.0"})`);
      }
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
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
              <div className="font-bold text-sm text-bambu-400">{cloud.email || cloud.uid} ({cloud.region})</div>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void handleCloudSync()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-bambu-500 text-white"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                {t("set.cloud_sync_now")}
              </button>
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
        )}

        {printers.length > 0 && (
          <div className="space-y-2 pt-2 border-t border-slate-200 dark:border-cockpit-border">
            <div className="text-xs font-semibold text-slate-400">{t("set.fleet_title")}</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {printers.map((pr) => (
                <div
                  key={pr.id}
                  className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border flex items-center justify-between text-xs"
                >
                  <div>
                    <div className="font-semibold">{pr.name || pr.model}</div>
                    <div className="font-mono text-slate-400">{pr.model} • {pr.serial_number}</div>
                  </div>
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
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* PC Pairing (QR on PC, Connect form on Android) */}
      <section className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4">
        <h2 className="font-bold text-sm flex items-center gap-2">
          <Wifi className="w-4 h-4 text-sky-400" />
          {t("set.section_pairing")}
        </h2>

        {transportMode === "pc_local" && pairInfo ? (
          <div className="flex flex-col sm:flex-row items-center gap-5">
            {pairInfo.qr_data_uri && (
              <img
                src={pairInfo.qr_data_uri}
                alt="Mobile Pair QR"
                className="w-36 h-36 rounded-xl bg-white p-2 border border-slate-300"
              />
            )}
            <div className="space-y-1.5 text-xs">
              <p className="text-slate-400">{t("set.pair_qr_hint")}</p>
              {pairInfo.lan_url && <div className="font-mono">LAN: {pairInfo.lan_url}</div>}
              {pairInfo.tailscale_url && <div className="font-mono">Tailscale: {pairInfo.tailscale_url}</div>}
            </div>
          </div>
        ) : (
          <div className="space-y-3 text-sm">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                placeholder="http://192.168.1.50:8090"
                value={pcUrl}
                onChange={(e) => setPcUrl(e.target.value)}
                className="px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono text-xs"
              />
              <input
                placeholder={t("set.pair_token")}
                value={pcToken}
                onChange={(e) => setPcToken(e.target.value)}
                className="px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono text-xs"
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => void setPairingAndConnect({ pcBaseUrl: pcUrl, pairToken: pcToken })}
                className="px-4 py-2 rounded-xl bg-bambu-500 text-white text-xs font-semibold"
              >
                {t("set.pair_save")}
              </button>
              {getNativeBridge()?.startQrScanner && (
                <button
                  type="button"
                  onClick={() => getNativeBridge()?.startQrScanner?.()}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-sky-500/15 text-sky-400 text-xs font-semibold"
                >
                  <QrCode className="w-4 h-4" />
                  {t("set.pair_scan_qr")}
                </button>
              )}
              {pairing.pcBaseUrl && (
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
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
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
      </section>

      {/* Backup, Debug Logs & Updates */}
      <section className="rounded-2xl p-5 bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border space-y-4">
        <h2 className="font-bold text-sm flex items-center gap-2">
          <HardDrive className="w-4 h-4 text-sky-400" />
          {t("set.section_backup")}
        </h2>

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

        {updateMsg && (
          <div className="text-xs font-mono text-bambu-400 flex items-center gap-1.5">
            <CheckCircle2 className="w-4 h-4" />
            {updateMsg}
          </div>
        )}
      </section>

      {/* Repair Before/After Modal */}
      <Modal open={repairOpen} title={t("set.repair_title")} onClose={() => setRepairOpen(false)} maxWidthClass="max-w-2xl">
        {repairBusy && !repairPreview ? (
          <div className="py-8 text-center text-sm text-slate-400">{t("common.loading")}</div>
        ) : !repairPreview || (repairPreview.affected_spools || []).length === 0 ? (
          <div className="py-8 text-center text-sm text-emerald-400">{t("set.repair_none")}</div>
        ) : (
          <div className="space-y-4">
            <div className="p-3 rounded-xl bg-bambu-500/10 border border-bambu-500/30 text-xs font-mono flex justify-between">
              <span>{t("set.repair_restored")}: <strong>+{repairPreview.total_recovered_g ?? 0} g</strong></span>
              <span>Colors fixed: <strong>{repairPreview.color_fixes_count ?? 0}</strong></span>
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
              <button type="button" onClick={() => setRepairOpen(false)} className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card">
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
            {transportMode === "pc_local" && (
              <a
                href="/api/debug/logs/download"
                className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-bambu-500 text-white"
              >
                {t("set.debug_download")}
              </a>
            )}
          </div>
          <pre className="p-3 rounded-xl bg-slate-950 text-slate-200 text-[11px] font-mono overflow-auto max-h-96 whitespace-pre-wrap">
            {(debugLogs?.entries || [])
              .map((e) => `[${e.ts || ""}] ${e.level || "INFO"} ${e.logger || ""}: ${e.message || ""}`)
              .join("\n") || "No debug entries recorded yet."}
          </pre>
        </div>
      </Modal>
    </div>
  );
};
