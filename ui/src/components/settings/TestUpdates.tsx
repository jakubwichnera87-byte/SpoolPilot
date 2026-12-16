import { useState } from "react";
import { ExternalLink, RefreshCw } from "lucide-react";
import { getNativeBridge } from "../../platform/androidBridge";
import { apiClient } from "../../platform/transport";
import { latestTestRelease, type GitHubReleasePayload } from "../../standalone/updaterCheck";
import { useAppStore } from "../../store/useAppStore";

const releases = "https://github.com/jakubwichnera87-byte/SpoolPilot/releases";
const api = "https://api.github.com/repos/jakubwichnera87-byte/SpoolPilot/releases?per_page=30";

export function TestUpdates({ version, sha }: { version: string; sha: string }) {
  const t = useAppStore(s => s.t);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ReturnType<typeof latestTestRelease>>();
  async function check() {
    setBusy(true);
    try {
      // GitHub is public. Do not pass server credentials or fall back to another channel.
      const list = await apiClient.requestAbsolute<GitHubReleasePayload[]>(api);
      setResult(latestTestRelease(list, version, sha));
    } catch {
      setResult(null);
    } finally {
      setBusy(false);
    }
  }
  function openRelease() {
    const url = result ? releases + "/tag/" + result.tag : releases;
    const bridge = getNativeBridge();
    if (bridge?.openExternalUrl) bridge.openExternalUrl(url);
    else window.open(url, "_blank", "noopener,noreferrer");
  }
  return <div data-testid="test-updates" className="w-full space-y-2 border-y border-slate-300 dark:border-cockpit-border py-3 text-xs">
    <div className="flex flex-wrap items-center gap-2">
      <strong className="font-mono">TEST {version}{sha && " · " + sha.slice(0, 7)}</strong>
      <button type="button" className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-bambu-500/15 text-bambu-400 font-semibold"
        onClick={() => void check()} disabled={busy} data-testid="btn-check-updates">
        <RefreshCw size={14} className={busy ? "animate-spin" : ""} />{t("set.updater_check")}
      </button>
      <button type="button" className="inline-flex items-center gap-1.5 py-2 font-semibold underline underline-offset-4"
        onClick={openRelease}><ExternalLink size={14} />{t("test.versions")}</button>
    </div>
    {result !== undefined && <p role="status" className="font-semibold">
      {result ? <>{t(result.newer ? "set.updater_available" : result.current ? "set.updater_uptodate" : "test.latest")}
        {" · TEST "}{result.version} ({result.sha.slice(0, 7)})</> : t("test.unavailable")}
    </p>}
    <p className="text-slate-500 dark:text-slate-400">{t("test.manual")}</p>
  </div>;
}
