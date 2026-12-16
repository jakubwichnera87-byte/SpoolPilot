import React, { useEffect, useRef, useState } from "react";
import jsQR from "jsqr";
import { parseLabel } from "../standalone/spoolLabels";
import { Camera, Link2, QrCode } from "lucide-react";
import { Modal } from "./Modal";
import { useAppStore } from "../store/useAppStore";
import { parseQrPairingUri } from "../platform/androidBridge";

interface QrScannerModalProps {
  open: boolean;
  spool?: boolean;
  onClose: () => void;
  onDetected: (rawPayload: string) => void;
}

function decode(source: HTMLVideoElement | HTMLImageElement, width: number, height: number, limit: number) {
  if (!width || !height) return null;
  const canvas = document.createElement("canvas");
  const scale = Math.min(limit > 720 ? 4 : 1, limit / Math.max(width, height));
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) return null;
  // A tiny screenshot of a printed label may contain only 2–3 pixels per
  // module. Retry at different scales for stills without slowing live video.
  const factors = limit > 720 ? [Math.min(1, scale), scale, scale * 0.75, scale * 0.5] : [scale];
  for (const factor of new Set(factors)) {
    canvas.width = Math.max(1, Math.round(width * factor));
    canvas.height = Math.max(1, Math.round(height * factor));
    context.drawImage(source, 0, 0, canvas.width, canvas.height);
    const data = context.getImageData(0, 0, canvas.width, canvas.height);
    const text = jsQR(data.data, data.width, data.height, { inversionAttempts: "dontInvert" })?.data.trim();
    if (text) return text;
  }
  return null;
}

export const QrScannerModal: React.FC<QrScannerModalProps> = ({ open, onClose, onDetected, spool }) => {
  const t = useAppStore((s) => s.t);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [cameraState, setCameraState] = useState<"idle" | "starting" | "active" | "unavailable">("idle");
  const [error, setError] = useState("");
  const [manualInput, setManualInput] = useState("");
  const detectedOnceRef = useRef(false);
  const sessionRef = useRef(0);

  const callbacks = useRef({ onClose, onDetected });
  useEffect(() => { callbacks.current = { onClose, onDetected }; }, [onClose, onDetected]);

  const accept = React.useCallback((text: string) => {
    if (detectedOnceRef.current || !(spool ? parseLabel(text) : parseQrPairingUri(text))) return false;
    detectedOnceRef.current = true;
    callbacks.current.onDetected(text);
    callbacks.current.onClose();
    return true;
  }, [spool]);

  useEffect(() => {
    const session = sessionRef;
    session.current++;
    if (!open) {
      setCameraState("idle");
      setError("");
      setManualInput("");
      detectedOnceRef.current = false;
      return;
    }

    let cancelled = false;
    let stream: MediaStream | null = null;
    let scanTimer: ReturnType<typeof setInterval> | null = null;

    const cleanup = () => {
      if (scanTimer) {
        clearInterval(scanTimer);
        scanTimer = null;
      }
      if (stream) {
        stream.getTracks().forEach((tr) => {
          try {
            tr.stop();
          } catch {
            // ignore
          }
        });
        stream = null;
      }
    };

    const startCamera = async () => {
      const hasMedia =
        typeof navigator !== "undefined" &&
        Boolean(navigator.mediaDevices) &&
        typeof navigator.mediaDevices.getUserMedia === "function";

      if (!hasMedia) {
        setCameraState("unavailable");
        return;
      }

      setCameraState("starting");
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: "environment" } },
          audio: false,
        });
        if (cancelled) {
          cleanup();
          return;
        }
        const vid = videoRef.current;
        if (vid) {
          vid.srcObject = stream;
          await vid.play().catch(() => {
            // autoplay policy handled by muted + playsInline
          });
        }

        if (cancelled) return cleanup();
        setCameraState("active");
        // WebView does not reliably expose BarcodeDetector. Decode a bounded
        // frame locally and keep a single camera stream across UI refreshes.
        scanTimer = setInterval(() => {
          if (cancelled || detectedOnceRef.current || !vid || vid.readyState < 2) return;
          try {
            const raw = decode(vid, vid.videoWidth, vid.videoHeight, 720);
            if (raw && accept(raw)) cleanup();
          } catch { /* Wait for another frame. */ }
        }, 350);
      } catch {
        cleanup();
        if (!cancelled) setCameraState("unavailable");
      }
    };

    void startCamera();

    return () => {
      cancelled = true;
      session.current++;
      cleanup();
    };
  }, [open, accept]);

  async function readPhoto(file: File) {
    const session = sessionRef.current;
    setError("");
    const url = URL.createObjectURL(file);
    try {
      if (file.size > 16 * 1024 * 1024 || !/^image\/(jpeg|png|webp)$/.test(file.type)) throw new Error();
      const image = new Image();
      image.src = url;
      await image.decode();
      if (sessionRef.current !== session) return;
      if (image.naturalWidth * image.naturalHeight > 32000000) throw new Error();
      const raw = decode(image, image.naturalWidth, image.naturalHeight, 1280);
      if (!raw || !accept(raw)) throw new Error();
    } catch { if (sessionRef.current === session) setError(t("labels.noPhoto")); }
    finally { URL.revokeObjectURL(url); }
  }

  const handleManualSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = manualInput.trim();
    if (!trimmed) return;
    if (!accept(trimmed)) setError(t(spool ? "labels.bad" : "set.pair_invalid_qr"));
  };

  return (
    <Modal open={open} title={t(spool ? "labels.scan" : "set.pair_qr_scanner_title")} onClose={onClose} maxWidthClass="max-w-md">
      <div className="space-y-4" data-testid="qr-scanner-modal">
        <div className="relative rounded-2xl overflow-hidden bg-slate-950 border border-slate-700 aspect-square max-h-72 mx-auto flex items-center justify-center">
          <video
            ref={videoRef}
            playsInline
            muted
            autoPlay
            className={`w-full h-full object-cover ${cameraState === "active" || cameraState === "starting" ? "block" : "hidden"}`}
          />
          {cameraState === "active" && (
            <div className="pointer-events-none absolute inset-6 border-2 border-bambu-400/80 rounded-2xl shadow-[0_0_0_9999px_rgba(0,0,0,0.35)]" />
          )}
          {cameraState === "unavailable" && (
            <div className="p-6 text-center space-y-2 text-xs text-slate-300">
              <Camera className="w-8 h-8 mx-auto text-slate-500" />
              <p>{t(spool ? "labels.missing" : "set.pair_qr_camera_unavailable")}</p>
            </div>
          )}
          {cameraState === "starting" && (
            <div className="absolute inset-0 flex items-center justify-center bg-slate-950/70 text-xs text-slate-300 gap-2">
              <QrCode className="w-4 h-4 animate-pulse text-bambu-400" />
              {t("common.loading")}
            </div>
          )}
        </div>

        <p className="text-xs text-slate-400 text-center">{t(spool ? "labels.hint" : "set.pair_qr_camera_hint")}</p>

        <label className="block rounded-xl p-2 text-center text-xs font-semibold bg-slate-100 dark:bg-cockpit-card cursor-pointer">
          {t("labels.photo")}
          <input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" data-testid="qr-photo"
            onChange={event => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) void readPhoto(file);
            }} />
        </label>
        {error && <p role="alert" className="text-sm text-red-600 dark:text-red-300">{error}</p>}
        <form onSubmit={handleManualSubmit} className="space-y-2.5 pt-2 border-t border-slate-200 dark:border-cockpit-border">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <Link2 className="w-3.5 h-3.5 text-sky-400" />
            <span>{t(spool ? "labels.enter" : "set.pair_qr_paste_placeholder")}</span>
          </div>
          <input
            type="text"
            data-testid="input-qr-manual-link"
            value={manualInput}
            onChange={(e) => setManualInput(e.target.value)}
            aria-label={t(spool ? "labels.code" : "set.pair_qr_paste_placeholder")}
            placeholder={spool ? "SP-XXXXX-XXXXX" : "spoolpilot://pair?lan=http://192.168.1.50:8090&t=..."}
            className="w-full px-3 py-2 rounded-xl bg-slate-100 dark:bg-cockpit-card border border-slate-300 dark:border-cockpit-border font-mono text-xs"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl text-xs bg-slate-200 dark:bg-cockpit-card"
            >
              {t("common.cancel")}
            </button>
            <button
              type="submit"
              data-testid="btn-qr-claim-manual"
              disabled={!manualInput.trim()}
              className="px-4 py-2 rounded-xl text-xs font-semibold bg-bambu-500 hover:bg-bambu-600 disabled:opacity-50 text-white"
            >
              {t(spool ? "labels.find" : "set.pair_qr_claim_btn")}
            </button>
          </div>
        </form>
      </div>
    </Modal>
  );
};
