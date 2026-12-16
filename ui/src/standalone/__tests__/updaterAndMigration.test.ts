import { beforeEach, describe, expect, it } from "vitest";

import {
  evaluateReleaseUpdate,
  extractReleaseBuildSha,
  latestTestRelease,
  shasMatch,
} from "../updaterCheck";
import { saveLocalSnapshot, loadLocalSnapshot, loadPairingConfig } from "../../platform/transport";

function createMemoryStorage() {
  const map = new Map<string, string>();
  return {
    getItem: (k: string) => (map.has(k) ? map.get(k)! : null),
    setItem: (k: string, v: string) => {
      map.set(k, String(v));
    },
    removeItem: (k: string) => {
      map.delete(k);
    },
    clear: () => map.clear(),
  };
}

describe("Updater Check — Zero False Positives", () => {
  it("only compares published TEST tags, even when stable or alpha have a newer date", () => {
    const installed = { tag_name: "test-10.0.4-bbbbbbb", prerelease: true, published_at: "2026-12-10" };
    const next = { ...installed, tag_name: "test-10.0.4-ccccccc", published_at: "2026-12-11" };
    const other = [
      { ...next, tag_name: "alpha-latest" }, { ...next, tag_name: "v12.0.0", prerelease: false },
      { ...next, tag_name: "test-11.0.0-aaaaaaa", draft: true },
      { ...next, tag_name: "test-10.0.5-aaaaaaa/x" },
    ];
    expect(latestTestRelease(other, "10.0.4", "bbbbbbb")).toBeNull();
    const list = [...other, installed, next];
    expect(latestTestRelease(list, "10.0.4", "bbbbbbb")?.newer).toBe(true);
    expect(latestTestRelease(list, "10.0.4", "ccccccc")?.current).toBe(true);
    expect(latestTestRelease(list, "10.0.5", "ddddddd")?.newer).toBe(false);
    expect(latestTestRelease(list, "10.0.4", "")?.newer).toBe(false);
    expect(latestTestRelease(list, "10.0.3", "ccccccc")?.newer).toBe(true);
  });
  it("reports up-to-date when installed Alpha SHA matches alpha-latest", () => {
    const res = evaluateReleaseUpdate({
      channel: "alpha",
      installedVersion: "10.0.1",
      installedSha: "890fcae",
      installedChannel: "alpha",
      release: {
        tag_name: "alpha-latest",
        name: "SpoolPilot Alpha (890fcae)",
        body: "- **Build SHA:** `890fcae`\n",
        assets: [
          {
            name: "SpoolPilot-alpha.apk",
            browser_download_url: "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/alpha-latest/SpoolPilot-alpha.apk",
          },
        ],
      },
    });
    expect(res.updateAvailable).toBe(false);
    expect(res.isUpToDate).toBe(true);
    expect(res.releaseSha).toBe("890fcae");
  });

  it("reports update available when alpha-latest has a newer commit SHA", () => {
    const res = evaluateReleaseUpdate({
      channel: "alpha",
      installedVersion: "10.0.1",
      installedSha: "3d25675",
      installedChannel: "alpha",
      release: {
        tag_name: "alpha-latest",
        name: "SpoolPilot Alpha (890fcae)",
        body: "- **Build SHA:** `890fcae`\n",
        assets: [
          {
            name: "SpoolPilot-alpha.apk",
            browser_download_url: "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/alpha-latest/SpoolPilot-alpha.apk",
          },
        ],
      },
    });
    expect(res.updateAvailable).toBe(true);
    expect(res.apkUrl).toContain("SpoolPilot-alpha.apk");
  });

  it("never falsely flags older Stable v9.5.6 as an update for Alpha v10.0.1", () => {
    const res = evaluateReleaseUpdate({
      channel: "stable",
      installedVersion: "10.0.1",
      installedSha: "890fcae",
      installedChannel: "alpha",
      release: {
        tag_name: "v9.5.6",
        name: "SpoolPilot v9.5.6",
        assets: [
          {
            name: "SpoolPilot-v9.5.6.apk",
            browser_download_url: "https://github.com/jakubwichnera87-byte/SpoolPilot/releases/download/v9.5.6/SpoolPilot-v9.5.6.apk",
          },
        ],
      },
    });
    expect(res.updateAvailable).toBe(false);
    expect(res.switchToStable).toBe(true);
  });

  it("extracts SHA from title parentheses and matches prefixes case-insensitively", () => {
    expect(extractReleaseBuildSha({ name: "SpoolPilot Alpha (AbC1234)" })).toBe("abc1234");
    expect(shasMatch("890fcae", "890fcae991122")).toBe(true);
    expect(shasMatch("dev", "890fcae")).toBe(false);
  });
});

describe("Lossless v9 -> v10 Pairing & Bambu Cloud Migration", () => {
  beforeEach(() => {
    const ls = createMemoryStorage();
    (globalThis as unknown as { localStorage: ReturnType<typeof createMemoryStorage> }).localStorage = ls;
  });

  it("keeps an intentional deletion and logout after migrating a legacy snapshot", () => {
    localStorage.setItem("bs_mob", JSON.stringify({ spools: [{ id: 8 }], cloud: { token: "old" } }));
    saveLocalSnapshot({ spools: [], cloud: null, cloudSession: null });
    expect(loadLocalSnapshot()).toMatchObject({ spools: [], cloud: null, cloudSession: null });
  });

  it("migrates pairing URLs, token, and Bambu Cloud credentials from legacy v9 bs_mob", () => {
    const legacyV9 = {
      lan_base_url: "http://192.168.1.50:8090",
      remote_base_url: "http://100.64.0.10:8090",
      pc_pair_token: "PAIR_SECRET_TOKEN_XYZ",
      cloud: {
        authenticated: true,
        token: "BAMBU_JWT_TOKEN_ABC",
        uid: "123456789",
        email: "user@example.com",
        region: "global",
      },
      spools: [{ id: 1, material: "PLA", color_name: "Ash Gray", remaining_g: 500 }],
    };
    localStorage.setItem("bs_mob", JSON.stringify(legacyV9));
    // Simulate an empty v10 snapshot written before migration
    localStorage.setItem("spoolpilot_v10_snapshot", JSON.stringify({ spools: [] }));

    const pairing = loadPairingConfig();
    expect(pairing.pcBaseUrl).toBe("http://192.168.1.50:8090");
    expect(pairing.tailscaleUrl).toBe("http://100.64.0.10:8090");
    expect(pairing.pairToken).toBe("PAIR_SECRET_TOKEN_XYZ");

    const snap = loadLocalSnapshot<{
      cloud?: { token?: string; email?: string };
      spools?: Array<{ id: number }>;
    }>();
    expect(snap?.cloud?.token).toBe("BAMBU_JWT_TOKEN_ABC");
    expect(snap?.cloud?.email).toBe("user@example.com");
    expect(snap?.spools?.length).toBe(1);
  });
});
