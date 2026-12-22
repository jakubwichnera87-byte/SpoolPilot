/**
 * Strict version & commit-SHA update evaluator for PC, Paired Android, and Standalone Android.
 * Prevents false "Update available" banners when the user is already running the latest alpha or stable build.
 */
import { getNativeBridge } from "../platform/androidBridge";

export type UpdateChannel = "stable" | "alpha";

export interface InstalledClientBuild {
  version: string;
  sha: string;
  channel: UpdateChannel | "test";
}

export interface GitHubReleasePayload {
  tag_name?: string;
  name?: string;
  body?: string;
  target_commitish?: string;
  published_at?: string;
  prerelease?: boolean;
  draft?: boolean;
  html_url?: string;
  assets?: Array<{
    name?: string;
    browser_download_url?: string;
  }>;
}

export interface EvaluatedUpdateResult {
  updateAvailable: boolean;
  isUpToDate: boolean;
  switchToStable: boolean;
  channel: UpdateChannel;
  installedVersion: string;
  installedSha: string;
  latestVersion: string;
  releaseSha: string;
  apkUrl: string;
  exeUrl: string;
}

export function normalizeUpdateChannel(raw: unknown): UpdateChannel {
  return String(raw || "")
    .trim()
    .toLowerCase() === "alpha"
    ? "alpha"
    : "stable";
}

export function parseSemver(ver: unknown): [number, number, number] {
  const s = String(ver || "")
    .trim()
    .replace(/^[vV]/, "");
  const m = s.match(/^(\d+)(?:\.(\d+))?(?:\.(\d+))?/);
  if (!m) return [0, 0, 0];
  return [Number(m[1] || 0), Number(m[2] || 0), Number(m[3] || 0)];
}

export function compareSemver(a: unknown, b: unknown): number {
  const pa = parseSemver(a);
  const pb = parseSemver(b);
  for (let i = 0; i < 3; i++) {
    const va = pa[i] ?? 0;
    const vb = pb[i] ?? 0;
    if (va !== vb) return va > vb ? 1 : -1;
  }
  return 0;
}

export function extractReleaseBuildSha(rel: GitHubReleasePayload): string {
  const texts = [String(rel.body || ""), String(rel.name || "")];
  const patterns = [
    /Build\s+SHA[*:\s`]+([0-9a-fA-F]{7,40})\b/i,
    /commit(?:_sha)?[*:\s=`]+([0-9a-fA-F]{7,40})\b/i,
    /\bsha\s*[:=][*\s`]*([0-9a-fA-F]{7,40})\b/i,
    /\(([0-9a-fA-F]{7,12})\)/,
  ];
  for (const txt of texts) {
    for (const pat of patterns) {
      const m = txt.match(pat);
      if (m && m[1]) return m[1].toLowerCase().slice(0, 12);
    }
  }
  const target = String(rel.target_commitish || "").trim();
  if (/^[0-9a-fA-F]{7,40}$/.test(target)) {
    return target.toLowerCase().slice(0, 12);
  }
  return "";
}

export function shasMatch(a: unknown, b: unknown): boolean {
  const sa = String(a || "")
    .trim()
    .toLowerCase();
  const sb = String(b || "")
    .trim()
    .toLowerCase();
  if (!sa || !sb || sa === "dev" || sb === "dev") return false;
  const cmpLen = Math.min(sa.length, sb.length, 12);
  if (cmpLen >= 7) {
    return sa.slice(0, cmpLen) === sb.slice(0, cmpLen);
  }
  return sa === sb;
}

export function getInstalledClientBuild(): InstalledClientBuild {
  const w = typeof window !== "undefined" ? (window as unknown as Record<string, unknown>) : {};
  const meta = (w.__SPOOLPILOT_BUILD__ || {}) as Partial<{
    version: string;
    sha: string;
    channel: string;
  }>;
  const nb = getNativeBridge();
  const nativeVer = nb && typeof nb.getAppVersion === "function" ? String(nb.getAppVersion() || "").trim() : "";
  const version = String(meta.version || nativeVer || "20.0.13")
    .trim()
    .replace(/^[vV]/, "");
  const rawSha = String(meta.sha || "").trim().toLowerCase();
  const sha = rawSha && rawSha !== "dev" ? rawSha.slice(0, 12) : "";
  const channel = meta.channel === "test" ? "test" : normalizeUpdateChannel(meta.channel);
  return { version, sha, channel };
}

// TEST has its own package ID and portable ZIP. Only offer the corresponding release page.
export function latestTestRelease(releases: GitHubReleasePayload[], version: string, sha: string) {
  const candidates = releases.flatMap(rel => {
    const tag = rel?.tag_name ?? "";
    const match = /^test-(\d+\.\d+\.\d+)-([0-9a-f]{7,40})$/.exec(tag);
    if (!match || rel.draft || !rel.prerelease || !rel.published_at) return [];
    const published = Date.parse(rel.published_at);
    if (!Number.isFinite(published)) return [];
    return [{ tag, version: match[1]!, sha: match[2]!, published }];
  });
  candidates.sort((a, b) => compareSemver(b.version, a.version) || b.published - a.published);
  const latest = candidates[0];
  if (!latest) return null;
  const same = candidates.find(row => shasMatch(row.sha, sha) && compareSemver(row.version, version) === 0);
  const diff = compareSemver(latest.version, version);
  const newer = diff > 0 || (diff === 0 && !!same && latest.published > same.published);
  return { ...latest, newer, current: diff === 0 && shasMatch(sha, latest.sha) };
}

export function evaluateReleaseUpdate(params: {
  channel: UpdateChannel;
  installedVersion: string;
  installedSha: string;
  installedChannel: UpdateChannel;
  release: GitHubReleasePayload;
}): EvaluatedUpdateResult {
  const { channel, installedVersion, installedSha, installedChannel, release } = params;
  const assets = Array.isArray(release.assets) ? release.assets : [];
  const apkAsset = assets.find((a) => String(a.name || "").toLowerCase().endsWith(".apk"));
  const exeAsset = assets.find(
    (a) =>
      String(a.name || "").toLowerCase().startsWith("spoolpilot_setup_") &&
      String(a.name || "").toLowerCase().endsWith(".exe"),
  );
  const tag = String(release.tag_name || "").trim();
  const latestVersion = tag.replace(/^[vV]/, "") || (channel === "alpha" ? "alpha-latest" : "0.0.0");
  const releaseSha = extractReleaseBuildSha(release);

  let updateAvailable = false;
  let switchToStable = false;

  if (channel === "alpha") {
    if (installedSha && releaseSha) {
      updateAvailable = !shasMatch(installedSha, releaseSha);
    } else if (installedChannel !== "alpha") {
      updateAvailable = true;
    } else {
      // Installed alpha build has no embedded SHA (e.g. local dev build) — never false-alarm unless newer semver
      updateAvailable = false;
    }
  } else {
    const newer = compareSemver(latestVersion, installedVersion) > 0;
    if (installedChannel === "alpha" && !newer) {
      // Do NOT falsely tell an alpha user that an older stable release is a new update!
      updateAvailable = false;
      switchToStable = true;
    } else {
      updateAvailable = newer;
    }
  }

  return {
    updateAvailable,
    isUpToDate: !updateAvailable,
    switchToStable,
    channel,
    installedVersion,
    installedSha,
    latestVersion,
    releaseSha,
    apkUrl: String(apkAsset?.browser_download_url || ""),
    exeUrl: String(exeAsset?.browser_download_url || ""),
  };
}
