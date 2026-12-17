import { getInstalledClientBuild } from "../standalone/updaterCheck";
import React, { useState } from "react";
import {
  LayoutDashboard,
  Layers3,
  Disc3,
  History,
  FileCode2,
  Settings,
  RefreshCw,
  Wifi,
  Cloud,
  Monitor,
  AlertTriangle,
  CheckCircle2,
  Bell,
  X,
} from "lucide-react";
import { useAppStore } from "../store/useAppStore";
import type { TabId } from "../types/domain";
import type { I18nKey } from "../i18n";
import { apiClient } from "../platform/transport";
import { Modal } from "./Modal";
import { SyncCenter } from "./settings/SyncCenter";

interface NotificationRow {
  id: number;
  title?: string;
  body?: string;
  severity?: string;
  is_read?: number | boolean;
  created_at?: string;
}

const NAV_ITEMS: Array<{ id: TabId; labelKey: I18nKey; icon: React.ComponentType<{ className?: string }> }> = [
  { id: "dashboard", labelKey: "nav.dashboard", icon: LayoutDashboard },
  { id: "spools", labelKey: "nav.spools", icon: Disc3 },
  { id: "history", labelKey: "nav.history", icon: History },
  { id: "gcode", labelKey: "nav.gcode", icon: FileCode2 },
  { id: "settings", labelKey: "nav.settings", icon: Settings },
];

export const Shell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const activeTab = useAppStore((s) => s.activeTab);
  const setTab = useAppStore((s) => s.setTab);
  const t = useAppStore((s) => s.t);
  const transportMode = useAppStore((s) => s.transportMode);
  const syncing = useAppStore((s) => s.syncing);
  const refreshAll = useAppStore((s) => s.refreshAll);
  const dashboard = useAppStore((s) => s.dashboard);
  const live = useAppStore((s) => s.live);
  const pendingOpsCount = useAppStore((s) => s.pendingOpsCount);
  const queueDamaged = useAppStore(s => s.queueDamaged);
  const syncCenterOpen = useAppStore(s => s.syncCenterOpen);
  const openSync = () => useAppStore.setState({ syncCenterOpen: true });
  const toasts = useAppStore((s) => s.toasts);
  const dismissToast = useAppStore((s) => s.dismissToast);
  const addToast = useAppStore((s) => s.addToast);

  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationRow[]>([]);
  const [notifLoading, setNotifLoading] = useState(false);

  const printers = dashboard?.printers_list || [];
  const activePrinter = dashboard?.printer_config || printers.find((p) => p.is_active) || null;
  const unreadNotifs = Number(dashboard?.unread_notifications || 0);

  const handleSwitchPrinter = async (printerId: number) => {
    try {
      await apiClient.request(`/api/printers/${printerId}/activate`, { method: "POST" });
      await refreshAll(false);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const openNotifications = async () => {
    setNotifOpen(true);
    if (transportMode === "android_standalone") return;
    setNotifLoading(true);
    try {
      const res = await apiClient.request<{ items?: NotificationRow[] }>("/api/notifications");
      setNotifications(res.items || []);
    } catch {
      setNotifications([]);
    } finally {
      setNotifLoading(false);
    }
  };

  const markAllRead = async () => {
    try {
      await apiClient.request("/api/notifications/read-all", { method: "POST", body: {} });
      await openNotifications();
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const clearNotifications = async () => {
    try {
      await apiClient.request("/api/notifications", { method: "DELETE" });
      setNotifications([]);
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const sendTestNotif = async () => {
    try {
      await apiClient.request("/api/notifications/test", { method: "POST", body: {} });
      await openNotifications();
      await refreshAll(true);
    } catch (err) {
      addToast(err instanceof Error ? err.message : t("common.error"), "error");
    }
  };

  const desktopRemoteInfo = useAppStore((s) => s.desktopRemoteInfo);
  const pairing = useAppStore((s) => s.pairing);
  const androidRoute = React.useSyncExternalStore(apiClient.subscribeRoute, apiClient.routeSnapshot);

  const modeBadge =
    transportMode === "pc_local"
      ? desktopRemoteInfo?.mode === "remote"
        ? {
            label:
              desktopRemoteInfo.route === "tailscale"
                ? t("status.remote_tailscale")
                : t("status.remote_lan"),
            icon: Wifi,
            cls: "bg-violet-500/15 text-violet-400 border-violet-500/30",
          }
        : { label: t("status.pc_local"), icon: Monitor, cls: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30" }
      : transportMode === "android_paired" && androidRoute === "offline"
        ? { label: t("status.pc_lost"), icon: AlertTriangle, cls: "bg-amber-500/15 text-amber-400 border-amber-500/30" }
      : transportMode === "android_paired"
        ? {
            label:
              pairing.connectionMode === "remote_client" || androidRoute === "tailscale"
                ? androidRoute === "tailscale"
                  ? t("status.remote_tailscale")
                  : t("status.remote_lan")
                : t("status.pc_connected"),
            icon: Wifi,
            cls:
              pairing.connectionMode === "remote_client"
                ? "bg-violet-500/15 text-violet-400 border-violet-500/30"
                : "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
          }
        : live.online && live.lan_connected
          ? { label: t("status.direct_lan"), icon: Wifi, cls: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30" }
          : { label: live.online && live.cloud_mqtt_connected ? "Bambu Cloud" : t("status.cloud_standalone"),
              icon: Cloud, cls: "bg-sky-500/15 text-sky-400 border-sky-500/30" };

  const ModeIcon = modeBadge.icon;
  const build = getInstalledClientBuild();
  const badge = build.channel === "stable" ? build.version.replace(/\.0$/, "") : build.channel.toUpperCase();
  React.useEffect(() => { window.scrollTo(0, 0); }, [activeTab]);

  return (
    <div className="workshop min-h-screen flex flex-col md:flex-row bg-[#f3f6fa] dark:bg-cockpit-bg text-slate-900 dark:text-slate-100">
      {/* Desktop Sidebar (PC >= 768px) */}
      <aside className="hidden md:flex md:flex-col md:w-52 md:shrink-0 md:sticky md:top-0 md:h-screen border-r border-slate-200 dark:border-cockpit-border bg-white dark:bg-cockpit-panel">
        <div className="brand">
          <Layers3 size={32} strokeWidth={2.5} />
          <span>SpoolPilot</span><small>{badge}</small>
        </div>

        <nav className="flex-1 p-3 space-y-1" aria-label={t("work.mainNav")}>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                aria-current={active ? "page" : undefined}
                data-testid={`nav-${item.id}`}
                onClick={() => setTab(item.id)}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition-colors ${
                  active
                    ? "bg-bambu-500/15 text-bambu-600 dark:text-bambu-400 border border-bambu-500/30"
                    : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-white/5 border border-transparent"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{t(item.labelKey)}</span>
              </button>
            );
          })}
        </nav>

        <div className="p-3 border-t border-slate-200 dark:border-cockpit-border space-y-2">
          <div className={`flex items-center gap-2 px-3 py-2 rounded-lg border text-xs font-medium ${modeBadge.cls}`}>
            <ModeIcon className="w-3.5 h-3.5 shrink-0" />
            <span className="truncate">{modeBadge.label}</span>
          </div>
          {(queueDamaged || pendingOpsCount > 0) && (
            <button type="button" onClick={openSync} className="text-xs px-3 py-2 rounded-lg bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-500/30">
              {queueDamaged ? t("sync.checkStorage") : t("work.queue") + " · " + pendingOpsCount}
            </button>
          )}
        </div>
      </aside>

      {/* Main content column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top bar */}
        <header className="sticky top-0 z-20 h-14 px-3 md:px-6 flex items-center justify-between gap-2 border-b border-slate-200 dark:border-cockpit-border bg-white/90 dark:bg-cockpit-panel/90 backdrop-blur">
          <div className="flex items-center gap-2 min-w-0 flex-1 overflow-hidden">
            <div className="md:hidden w-7 h-7 rounded-lg bg-bambu-500/15 border border-bambu-500/40 flex items-center justify-center shrink-0">
              <Layers3 className="w-5 h-5 text-bambu-500" />
            </div>

            {printers.length > 1 ? (
              <select
                aria-label={t("dash.active_printer")}
                value={activePrinter?.id ?? ""}
                onChange={(e) => void handleSwitchPrinter(Number(e.target.value))}
                className="bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border rounded-lg px-2 py-1 text-xs font-semibold truncate w-full max-w-[130px] sm:max-w-[200px] min-w-0"
              >
                {printers.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name || p.model}
                  </option>
                ))}
              </select>
            ) : (
              <div className="font-semibold text-sm truncate">
                {activePrinter ? activePrinter.name || activePrinter.model : "SpoolPilot"}
              </div>
            )}

            <span
              className={`hidden sm:inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium border shrink-0 ${
                live.online
                  ? "bg-emerald-500/15 text-emerald-500 border-emerald-500/30"
                  : "bg-slate-500/15 text-slate-400 border-slate-500/30"
              }`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${live.online ? "bg-emerald-400 animate-pulse" : "bg-slate-400"}`} />
              {live.awaiting_report ? t("link.wait") : live.online ? t("status.online") : t("status.offline")}
            </span>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
            {(queueDamaged || pendingOpsCount > 0) && (
              <button type="button" aria-label={queueDamaged ? t("sync.checkStorage") : t("sync.pending") + " " + pendingOpsCount} onClick={openSync}
                data-testid="mobile-pending-ops-badge"
                className="md:hidden inline-flex items-center px-2 py-2 rounded-full text-[11px] font-mono font-semibold bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-500/30"
              >
                {queueDamaged ? "!" : "+" + pendingOpsCount}
              </button>
            )}
            <span className={`md:hidden inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-medium ${modeBadge.cls}`}>
              <ModeIcon className="w-3 h-3 shrink-0" />
              <span className="max-w-[100px] truncate">{modeBadge.label}</span>
            </span>

            {transportMode !== "android_standalone" && (
              <button
                type="button"
                data-testid="btn-notifications"
                onClick={() => void openNotifications()}
                aria-label={t("notif.title")}
                className="relative p-2 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border transition-colors"
              >
                <Bell className="w-3.5 h-3.5" />
                {unreadNotifs > 0 && (
                  <span className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-bambu-500 text-white text-[10px] font-bold flex items-center justify-center">
                    {unreadNotifs > 9 ? "9+" : unreadNotifs}
                  </span>
                )}
              </button>
            )}

            <button
              type="button"
              aria-label={t("status.sync_now")}
              onClick={() => void refreshAll(false)}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-100 hover:bg-slate-200 dark:bg-cockpit-card dark:hover:bg-white/10 border border-slate-300 dark:border-cockpit-border transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${syncing ? "animate-spin text-bambu-500" : ""}`} />
              <span className="hidden sm:inline">{syncing ? t("status.syncing") : t("status.sync_now")}</span>
            </button>
          </div>
        </header>

        {/* Cloud session expired banner */}
        {(dashboard?.cloud?.session_expired || live.cloud_session_expired) && (
          <div className="mx-4 md:mx-6 mt-3 px-4 py-2.5 rounded-xl bg-amber-500/15 border border-amber-500/40 text-amber-300 flex items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 text-amber-400" />
              <span>{t("status.session_expired")}</span>
            </div>
            <button
              type="button"
              onClick={() => setTab("settings")}
              className="px-2.5 py-1 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 font-semibold shrink-0"
            >
              {t("dash.go_settings")}
            </button>
          </div>
        )}

        {/* Main Scrollable Screen */}
        <main className="flex-1 p-4 md:p-6 pb-24 md:pb-8 max-w-7xl w-full mx-auto">
          {activeTab !== "gcode" && (
            <div className="page-title">
              <h1>{activeTab === "settings" ? t("nav.settings") : t(`work.${activeTab}`)}</h1>
              <small className="md:hidden">{badge}</small>
            </div>
          )}
          {children}
        </main>
      </div>

      {/* Mobile Bottom Navigation (5 clean tabs, zero More drawer) */}
      <nav
        aria-label={t("work.mobileNav")} data-testid="mobile-tabs"
        className="md:hidden fixed bottom-0 inset-x-0 z-30 h-16 border-t border-slate-200 dark:border-cockpit-border bg-white/95 dark:bg-cockpit-panel/95 backdrop-blur flex items-center justify-around px-1"
      >
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              aria-current={active ? "page" : undefined}
              data-testid={`mob-nav-${item.id}`}
              onClick={() => setTab(item.id)}
              className={`flex flex-col items-center justify-center flex-1 py-1.5 rounded-xl transition-colors ${
                active ? "text-bambu-500" : "text-slate-500 dark:text-cockpit-muted"
              }`}
            >
              <Icon className={`w-5 h-5 ${active ? "stroke-[2.4]" : ""}`} />
              <span className="text-[10px] font-medium mt-0.5 truncate max-w-[64px]">{t(item.labelKey)}</span>
            </button>
          );
        })}
      </nav>

      {/* Notifications Modal */}
      {syncCenterOpen && <SyncCenter />}
      <Modal open={notifOpen} title={t("notif.title")} onClose={() => setNotifOpen(false)} maxWidthClass="max-w-lg">
        <div className="space-y-3" data-testid="modal-notifications">
          <div className="flex flex-wrap justify-end gap-2">
            <button
              type="button"
              onClick={() => void sendTestNotif()}
              className="px-2.5 py-1 rounded-lg text-xs bg-bambu-500/15 text-bambu-400 font-semibold"
            >
              {t("notif.test")}
            </button>
            <button
              type="button"
              onClick={() => void markAllRead()}
              className="px-2.5 py-1 rounded-lg text-xs bg-slate-200 dark:bg-cockpit-card"
            >
              {t("notif.mark_read")}
            </button>
            <button
              type="button"
              onClick={() => void clearNotifications()}
              className="px-2.5 py-1 rounded-lg text-xs text-red-400 bg-red-500/10"
            >
              {t("notif.clear")}
            </button>
          </div>

          {notifLoading ? (
            <div className="py-6 text-center text-xs text-slate-400">{t("common.loading")}</div>
          ) : notifications.length === 0 ? (
            <div className="py-6 text-center text-xs text-slate-400">{t("notif.empty")}</div>
          ) : (
            <div className="space-y-2 max-h-80 overflow-y-auto">
              {notifications.map((n) => (
                <div
                  key={n.id}
                  className={`p-3 rounded-xl border text-xs space-y-1 ${
                    n.is_read
                      ? "bg-slate-50/50 dark:bg-cockpit-card/50 border-slate-200 dark:border-cockpit-border opacity-75"
                      : "bg-white dark:bg-cockpit-card border-bambu-500/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{n.title || "SpoolPilot"}</span>
                    <span className="text-[10px] font-mono text-slate-400">
                      {String(n.created_at || "").slice(0, 16)}
                    </span>
                  </div>
                  {n.body && <p className="text-slate-500 dark:text-slate-300">{n.body}</p>}
                </div>
              ))}
            </div>
          )}
        </div>
      </Modal>

      {/* Toasts */}
      {toasts.length > 0 && (
        <div aria-live="polite" className="pointer-events-none fixed bottom-20 md:bottom-5 right-4 z-50 flex flex-col gap-2 max-w-[min(24rem,calc(100vw-2rem))]">
          {toasts.map((toast) => (
            <div
              key={toast.id}
              className={`flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl shadow-lg border text-xs font-medium backdrop-blur ${
                toast.kind === "error"
                  ? "bg-red-950/90 border-red-500/40 text-red-100"
                  : toast.kind === "success"
                    ? "bg-emerald-950/90 border-emerald-500/40 text-emerald-100"
                    : "bg-slate-900/95 border-slate-700 text-slate-100"
              }`}
            >
              {toast.kind === "error" ? (
                <AlertTriangle className="w-4 h-4 text-red-400 shrink-0" />
              ) : (
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              )}
              <span className="flex-1 min-w-0 break-words">{toast.text}</span>
              <button type="button" aria-label={t("common.close")} onClick={() => dismissToast(toast.id)} className="pointer-events-auto opacity-70 hover:opacity-100">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
