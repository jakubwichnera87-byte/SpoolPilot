import { a1Model } from "../../standalone/printPlanning";
import React, { useEffect, useState } from "react";
import { Modal } from "../Modal";
import { localizeMessage } from "../../i18n/messages";
import { useAppStore } from "../../store/useAppStore";
import { apiClient } from "../../platform/transport";
import type { PrinterConfig } from "../../types/domain";

interface CloudDeviceItem {
  dev_id?: string;
  name?: string;
  dev_product_name?: string;
  dev_model_name?: string;
  dev_access_code?: string;
  online?: boolean;
}

interface PrinterBindModalProps {
  open: boolean;
  editingPrinter: PrinterConfig | null;
  onClose: () => void;
}

const BAMBU_MODELS = ["A1 Mini", "A1", "P1S", "P1P", "X1 Carbon", "X1E", "H2D", "H2S"];

export const PrinterBindModal: React.FC<PrinterBindModalProps> = ({ open, editingPrinter, onClose }) => {
  const t = useAppStore((s) => s.t);
  const language = useAppStore((s) => s.settings.language);
  const transportMode = useAppStore((s) => s.transportMode);
  const applyLocalPrinterSave = useAppStore((s) => s.applyLocalPrinterSave);
  const refreshAll = useAppStore((s) => s.refreshAll);
  const addToast = useAppStore((s) => s.addToast);

  const [form, setForm] = useState({
    lan_only: false,
    name: "",
    model: "A1 Mini",
    serial_number: "",
    ip_address: "",
    access_code: "",
    ams_type: "ams_lite",
    ams_count: 1,
  });
  const [clearLan, setClearLan] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; msg: string } | null>(null);
  const [cloudDevices, setCloudDevices] = useState<CloudDeviceItem[]>([]);
  const [loadingCloud, setLoadingCloud] = useState(false);
  const [lanDiscovered, setLanDiscovered] = useState<
    Array<{
      ip_address: string;
      serial_number: string;
      name: string;
      model: string;
      lan_only?: boolean;
    }>
  >([]);
  const [scanningLan, setScanningLan] = useState(false);
  const [lanScannedOnce, setLanScannedOnce] = useState(false);

  const handleScanLanSsdp = async () => {
    setScanningLan(true);
    setLanScannedOnce(true);
    try {
      const res = await apiClient.request<{
        discovered?: Array<{
          ip_address: string;
          serial_number: string;
          name: string;
          model: string;
          lan_only?: boolean;
        }>;
      }>("/api/lan/discover", { method: "POST", body: {} });
      setLanDiscovered(Array.isArray(res.discovered) ? res.discovered : []);
    } catch {
      setLanDiscovered([]);
    } finally {
      setScanningLan(false);
    }
  };

  const loadCloudDevices = async () => {
    setLoadingCloud(true);
    try {
      const res = await apiClient.request<{ devices?: CloudDeviceItem[] }>("/api/cloud/devices");
      setCloudDevices(Array.isArray(res.devices) ? res.devices : []);
    } catch {
      setCloudDevices([]);
    } finally {
      setLoadingCloud(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    setTestResult(null);
    setClearLan(false);
    setLanDiscovered([]);
    setLanScannedOnce(false);
    if (editingPrinter) {
      setForm({
        lan_only: editingPrinter.lan_only === true,
        name: editingPrinter.name || "",
        model: editingPrinter.model || "A1 Mini",
        serial_number: editingPrinter.serial_number || "",
        ip_address: editingPrinter.ip_address || "",
        access_code: editingPrinter.access_code || "",
        ams_type: editingPrinter.ams_type || "ams_lite",
        ams_count: Number(editingPrinter.ams_count ?? 1),
      });
    } else {
      setForm({
        lan_only: false,
        name: "",
        model: "A1 Mini",
        serial_number: "",
        ip_address: "",
        access_code: "",
        ams_type: "ams_lite",
        ams_count: 1,
      });
      if (transportMode !== "android_standalone") {
        void loadCloudDevices();
      }
    }
  }, [open, editingPrinter, transportMode]);

  const handleTestConnection = async () => {
    if (transportMode === "android_standalone") return;
    setTesting(true);
    setTestResult(null);
    try {
      const res = await apiClient.request<{ ok?: boolean; message?: string; detail?: string }>(
        "/api/printers/test-connection",
        {
          method: "POST",
          body: {
            printer_id: editingPrinter?.id ?? undefined,
            driver_type: "bambu",
            model: form.model,
            serial_number: form.serial_number.trim(),
            ip_address: form.ip_address.trim(),
            access_code: form.access_code.trim(),
          },
        },
      );
      setTestResult({
        ok: Boolean(res.ok),
        msg: res.message || res.detail || (res.ok ? "OK" : t("common.error")),
      });
    } catch (err) {
      setTestResult({
        ok: false,
        msg: err instanceof Error ? err.message : t("common.error"),
      });
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const sn = form.serial_number.trim();
    if (form.lan_only && (clearLan || !form.ip_address.trim())) {
      addToast(t("set.lan_required"), "error");
      return;
    }
    if (!sn) {
      addToast(t("set.printer_serial"), "error");
      return;
    }
    try {
      if (transportMode === "android_standalone") {
        applyLocalPrinterSave({
          id: editingPrinter?.id ?? undefined,
          clear_lan: clearLan,
          name: form.name.trim() || `Bambu Lab ${form.model}`,
          model: form.model,
          serial_number: sn,
          lan_only: form.lan_only,
          ip_address: form.ip_address.trim(),
          access_code: form.access_code.trim(),
          ams_type: form.ams_type,
          ams_count: Number(form.ams_count || 1),
        });
        onClose();
        addToast(t("common.saved"), "success");
        return;
      }

      if (editingPrinter) {
        await apiClient.request(`/api/printers/${editingPrinter.id}`, {
          method: "PATCH",
          body: {
            name: form.name.trim() || `Bambu Lab ${form.model}`,
            model: form.model,
            serial_number: sn,
            lan_only: form.lan_only,
            ip_address: form.ip_address.trim(),
            clear_lan: clearLan,
            expected_serial: editingPrinter.serial_number,
            ...(form.access_code.trim() ? { access_code: form.access_code.trim() } : {}),
            ams_type: form.ams_type,
            ams_count: Number(form.ams_count || 1),
          },
        });
      } else {
        await apiClient.request("/api/printers", {
          method: "POST",
          body: {
            driver_type: "bambu",
            name: form.name.trim() || `Bambu Lab ${form.model}`,
            model: form.model,
            serial_number: sn,
            lan_only: form.lan_only,
            ip_address: form.ip_address.trim(),
            access_code: form.access_code.trim(),
            ams_type: form.ams_type,
            ams_count: Number(form.ams_count || 1),
            set_active: true,
          },
        });
      }
      onClose();
      addToast(t("common.saved"), "success");
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  return (
    <Modal
      open={open}
      title={editingPrinter ? t("set.printer_modal_edit") : t("set.printer_modal_add")}
      onClose={onClose}
      maxWidthClass="max-w-xl"
    >
      <form onSubmit={(e) => void handleSave(e)} className="space-y-3.5 text-xs" data-testid="modal-printer-bind">
        {transportMode !== "android_standalone" && (
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-cockpit-card border border-slate-200 dark:border-cockpit-border space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-slate-500 dark:text-slate-300">
                {editingPrinter ? t("work.discovery") : t("set.printer_cloud_devices")}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  data-testid="btn-lan-ssdp-discover"
                  disabled={scanningLan}
                  onClick={() => void handleScanLanSsdp()}
                  className="px-2.5 py-0.5 rounded-lg text-[11px] font-semibold bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-400 border border-emerald-500/30"
                >
                  {scanningLan ? t("lan.discover_scanning") : `🔍 ${t("lan.discover_btn")}`}
                </button>
                {!editingPrinter && (
                  <button
                    type="button"
                    disabled={loadingCloud}
                    onClick={() => void loadCloudDevices()}
                    className="px-2 py-0.5 rounded-lg text-[11px] font-semibold bg-bambu-500/15 hover:bg-bambu-500/25 text-bambu-400"
                  >
                    {loadingCloud ? t("common.loading") : t("common.refresh")}
                  </button>
                )}
              </div>
            </div>

            {lanDiscovered.length > 0 && (
              <div className="flex flex-wrap gap-1.5" data-testid="lan-discovered-list">
                {lanDiscovered.map((dev) => (
                  <button
                    key={`${dev.serial_number}-${dev.ip_address}`}
                    type="button"
                    onClick={() =>
                      setForm((prev) => ({
                        ...prev,
                        lan_only: dev.lan_only === true,
                        name: dev.name || prev.name || `Bambu Lab ${dev.model}`,
                        model: a1Model(dev.model) || (BAMBU_MODELS.includes(dev.model) ? dev.model : prev.model),
                        serial_number: dev.serial_number || prev.serial_number,
                        ip_address: dev.ip_address || (dev.serial_number === prev.serial_number ? prev.ip_address : ""),
                        access_code: dev.serial_number === prev.serial_number ? prev.access_code : "",
                      }))
                    }
                    className="px-2.5 py-1 rounded-lg text-[11px] font-mono bg-emerald-500/10 border border-emerald-500/40 hover:bg-emerald-500/20 text-emerald-300"
                  >
                    ⚡ {dev.name} • {dev.ip_address} {dev.lan_only ? "[LAN-Only]" : ""}
                  </button>
                ))}
              </div>
            )}
            {lanScannedOnce && !scanningLan && lanDiscovered.length === 0 && (
              <div className="text-[11px] text-slate-400">{t("lan.discover_none")}</div>
            )}

            {!editingPrinter &&
              (cloudDevices.length > 0 ? (
                <div className="flex flex-wrap gap-1.5">
                  {cloudDevices.map((dev, idx) => (
                    <button
                      key={dev.dev_id || idx}
                      type="button"
                      onClick={() => {
                        const modelName = dev.dev_product_name || dev.dev_model_name || "A1 Mini";
                        setForm((prev) => ({
                          ...prev,
                          name: dev.name || prev.name || `Bambu Lab ${modelName}`,
                          model: a1Model(dev.dev_model_name) || a1Model(modelName) || modelName,
                          serial_number: dev.dev_id || prev.serial_number,
                          lan_only: false,
                          access_code: dev.dev_access_code || (dev.dev_id === prev.serial_number ? prev.access_code : ""),
                          ip_address: dev.dev_id === prev.serial_number ? prev.ip_address : "",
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
              ))}
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.printer_name")}</span>
            <input
              type="text"
              data-testid="input-printer-name"
              value={form.name}
              onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
              placeholder="Bambu Lab A1 Mini"
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>

          <label className="space-y-1">
            <span className="text-slate-400">{t("set.printer_model")}</span>
            <select
              data-testid="select-printer-model"
              value={form.model}
              onChange={(e) => setForm((p) => ({ ...p, model: e.target.value }))}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              {BAMBU_MODELS.map((mdl) => (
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
            value={form.serial_number}
            onChange={(e) => setForm((p) => ({ ...p, serial_number: e.target.value }))}
            placeholder="0309CA4C0501234"
            className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
          />
        </label>

        <label className="flex items-start gap-3 rounded-xl border border-slate-300 dark:border-cockpit-border p-3 cursor-pointer">
          <input type="checkbox" role="switch" className="mt-1 h-5 w-5 shrink-0 accent-emerald-500"
            data-testid="printer-lan-only" checked={form.lan_only}
            onChange={(e) => {
              if (e.target.checked) setClearLan(false);
              setForm((v) => ({ ...v, lan_only: e.target.checked }));
            }} />
          <span>
            <span className="block font-semibold">{t("set.lan_only")}</span>
            <span className="block text-xs mt-1 text-slate-600 dark:text-slate-300">
              {t(form.lan_only ? "set.lan_on" : "set.lan_off")}
            </span>
          </span>
        </label>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.printer_ip")}</span>
            <input
              type="text"
              disabled={clearLan}
              data-testid="input-printer-ip"
              value={form.ip_address}
              onChange={(e) => setForm((p) => ({ ...p, ip_address: e.target.value }))}
              placeholder="192.168.1.50"
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>

          <label className="space-y-1">
            <span className="text-slate-400">{t("set.printer_access_code")}</span>
            <input
              type="password"
              disabled={clearLan}
              data-testid="input-printer-access-code"
              value={form.access_code}
              onChange={(e) => setForm((p) => ({ ...p, access_code: e.target.value }))}
              placeholder="12345678"
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
        </div>

        {editingPrinter && (
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              data-testid="clear-printer-lan"
              checked={clearLan}
              onChange={(e) => { setClearLan(e.target.checked); if (e.target.checked) setForm(p => ({ ...p, lan_only: false })); }}
            />
            {t("set.clear_lan")}
          </label>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="space-y-1">
            <span className="text-slate-400">{t("set.printer_ams_type")}</span>
            <select
              data-testid="select-printer-ams-type"
              value={form.ams_type}
              onChange={(e) => setForm((p) => ({ ...p, ams_type: e.target.value }))}
              className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            >
              <option value="ams_lite">{t("work.lite")}</option>
              <option value="ams_std">{t("work.standard")}</option>
              <option value="ams_2_pro">AMS 2 Pro / HT</option>
              <option value="none">{t("work.ext")}</option>
            </select>
          </label>

          <label className="space-y-1">
            <span className="text-slate-400">{t("set.printer_ams_count")}</span>
            <input
              type="number"
              min={0}
              max={4}
              data-testid="input-printer-ams-count"
              value={form.ams_count}
              onChange={(e) => setForm((p) => ({ ...p, ams_count: Number(e.target.value) }))}
              className="w-full px-3 py-2 rounded-xl font-mono bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border"
            />
          </label>
        </div>

        {testResult && (
          <div
            data-testid="printer-test-result"
            className={`p-2.5 rounded-xl font-mono text-[11px] border ${
              testResult.ok
                ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-400"
                : "bg-amber-500/10 border-amber-500/30 text-amber-400"
            }`}
          >
            {localizeMessage(testResult.msg, language)}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
          {transportMode !== "android_standalone" ? (
            <button
              type="button"
              data-testid="btn-test-printer-connection"
              disabled={testing || clearLan}
              onClick={() => void handleTestConnection()}
              className="px-3.5 py-2 rounded-xl text-xs font-semibold bg-sky-500/15 hover:bg-sky-500/25 disabled:opacity-50 text-sky-400 border border-sky-500/30"
            >
              {testing ? t("common.loading") : t("set.printer_test_conn")}
            </button>
          ) : (
            <span />
          )}

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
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
  );
};
