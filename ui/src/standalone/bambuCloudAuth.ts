/**
 * Direct Bambu Cloud authentication & fleet discovery for Android Standalone mode
 * (works when PC is turned off or unpaired via NativeBridge.httpRequestAsync).
 */
import { apiClient } from "../platform/transport";
import type { CloudSessionSnapshot } from "../store/storeHelpers";
import type { PrinterConfig } from "../types/domain";

export function getBambuCloudBaseHost(region?: string | null): string {
  const r = String(region || "global")
    .trim()
    .toLowerCase();
  return r === "china" || r === "cn" ? "https://api.bambulab.cn" : "https://api.bambulab.com";
}

export function decodeBambuJwtUid(token: string): string {
  try {
    const parts = String(token || "")
      .trim()
      .split(".");
    const payloadPart = parts[1];
    if (!payloadPart) return "";
    const b64 = payloadPart.replace(/-/g, "+").replace(/_/g, "/");
    const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
    const decoded = JSON.parse(atob(padded)) as Record<string, unknown>;
    const rawUid = decoded.uid ?? decoded.user_id ?? decoded.sub ?? "";
    return String(rawUid || "").trim();
  } catch {
    return "";
  }
}

export interface StandaloneCloudLoginResult {
  status: "ok" | "verify_code" | "tfa" | "error";
  accessToken?: string;
  tfaKey?: string;
  message?: string;
}

export async function standaloneCloudLogin(
  email: string,
  password: string,
  region: string,
): Promise<StandaloneCloudLoginResult> {
  const baseHost = getBambuCloudBaseHost(region);
  const res = await apiClient.requestAbsolute<{
    accessToken?: string;
    loginType?: string;
    tfaKey?: string;
    message?: string;
    error?: string;
  }>(`${baseHost}/v1/user-service/user/login`, {
    method: "POST",
    body: { account: email.trim(), password, apiError: "" },
    timeoutMs: 15000,
  });

  if (res.accessToken) {
    return { status: "ok", accessToken: String(res.accessToken) };
  }
  if (res.loginType === "verifyCode") {
    try {
      await apiClient.requestAbsolute(`${baseHost}/v1/user-service/user/sendemail/code`, {
        method: "POST",
        body: { email: email.trim(), type: "codeLogin" },
        timeoutMs: 12000,
      });
    } catch {
      // Bambu sometimes already triggered email delivery during /login
    }
    return {
      status: "verify_code",
      message: "Enter the 6-digit verification code sent to your Bambu Lab email.",
    };
  }
  if (res.loginType === "tfa" || res.tfaKey) {
    return {
      status: "tfa",
      tfaKey: String(res.tfaKey || ""),
      message: "Enter your 6-digit 2FA authenticator code.",
    };
  }
  return {
    status: "error",
    message: String(res.message || res.error || "Bambu Cloud login failed."),
  };
}

export async function standaloneCloudVerify(params: {
  email: string;
  code: string;
  region: string;
  mode: "email" | "tfa";
  tfaKey?: string;
}): Promise<StandaloneCloudLoginResult> {
  const baseHost = getBambuCloudBaseHost(params.region);
  if (params.mode === "tfa" && params.tfaKey) {
    const res = await apiClient.requestAbsolute<{
      accessToken?: string;
      token?: string;
      message?: string;
      error?: string;
    }>(`${baseHost.replace("api.", "")}/api/sign-in/tfa`, {
      method: "POST",
      body: { tfaKey: params.tfaKey, tfaCode: params.code.trim() },
      timeoutMs: 15000,
    });
    const tok = res.accessToken || res.token;
    if (tok) return { status: "ok", accessToken: String(tok) };
    return { status: "error", message: String(res.message || res.error || "Invalid 2FA code.") };
  }

  const res = await apiClient.requestAbsolute<{
    accessToken?: string;
    message?: string;
    error?: string;
  }>(`${baseHost}/v1/user-service/user/login`, {
    method: "POST",
    body: { account: params.email.trim(), code: params.code.trim() },
    timeoutMs: 15000,
  });
  if (res.accessToken) {
    return { status: "ok", accessToken: String(res.accessToken) };
  }
  return {
    status: "error",
    message: String(res.message || res.error || "Invalid verification code."),
  };
}

function normalizeBambuModel(raw: string): string {
  const u = String(raw || "").trim().toUpperCase();
  if (u.includes("MINI") || u === "N1") return "A1 Mini";
  if (u === "A1" || u.includes("A1") || u === "N2S") return "A1";
  if (u.includes("P1S")) return "P1S";
  if (u.includes("P1P")) return "P1P";
  if (u.includes("X1E")) return "X1E";
  if (u.includes("X1C") || u.includes("CARBON")) return "X1C";
  if (u.includes("H2D")) return "H2D";
  return String(raw || "A1 Mini").trim() || "A1 Mini";
}

export async function standaloneFetchCloudProfileAndPrinters(
  token: string,
  email: string,
  region: string,
): Promise<{ cloudSession: CloudSessionSnapshot; printers: PrinterConfig[] }> {
  const cleanToken = String(token || "").trim();
  const normRegion =
    String(region || "global")
      .trim()
      .toLowerCase() === "china" ||
    String(region || "")
      .trim()
      .toLowerCase() === "cn"
      ? "china"
      : "global";
  const baseHost = getBambuCloudBaseHost(normRegion);

  let uid = decodeBambuJwtUid(cleanToken);
  let resolvedEmail = String(email || "").trim();

  if (!uid || !resolvedEmail) {
    try {
      const pref = await apiClient.requestAbsolute<{
        uid?: string | number;
        name?: string;
        account?: string;
        email?: string;
      }>(`${baseHost}/v1/user-service/my/preference`, {
        method: "GET",
        bearerToken: cleanToken,
        timeoutMs: 10000,
      });
      if (!uid && pref.uid != null) uid = String(pref.uid).trim();
      if (!resolvedEmail) resolvedEmail = String(pref.email || pref.account || pref.name || "").trim();
    } catch {
      // non-fatal if JWT already gave us uid
    }
  }

  const printers: PrinterConfig[] = [];
  try {
    const bindRes = await apiClient.requestAbsolute<{
      devices?: Array<{
        dev_id?: string;
        name?: string;
        dev_product_name?: string;
        dev_model_name?: string;
        dev_access_code?: string;
      }>;
    }>(`${baseHost}/v1/iot-service/api/user/bind`, {
      method: "GET",
      bearerToken: cleanToken,
      timeoutMs: 12000,
    });
    const devs = Array.isArray(bindRes.devices) ? bindRes.devices : [];
    devs.forEach((d, idx) => {
      const sn = String(d.dev_id || "").trim();
      if (!sn) return;
      const model = normalizeBambuModel(String(d.dev_product_name || d.dev_model_name || "A1 Mini"));
      printers.push({
        id: idx + 1,
        name: String(d.name || model).trim(),
        model,
        serial_number: sn,
        access_code: String(d.dev_access_code || "").trim(),
        ams_type: model.includes("A1") ? "ams_lite" : "ams_std",
        ams_count: 1,
        is_active: idx === 0,
      });
    });
  } catch {
    // non-fatal; user may already have local printer saved
  }

  return {
    cloudSession: {
      authenticated: Boolean(cleanToken),
      token: cleanToken,
      uid,
      email: resolvedEmail,
      region: normRegion,
    },
    printers,
  };
}
