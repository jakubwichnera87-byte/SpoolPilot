import React, { useEffect, useRef, useState } from "react";
import { Camera, Link2, QrCode } from "lucide-react";
import { Modal } from "./Modal";
import { useAppStore } from "../store/useAppStore";
import { parseQrPairingUri } from "../platform/androidBridge";

interface QrScannerModalProps {
  open: boolean;
  onClose: () => void;
  onDetected: (rawPayload: string) => void;
}

interface BarcodeDetectorResult {
  rawValue?: string;
}

interface BarcodeDetectorLike {
  detect: (source: HTMLVideoElement) => Promise<BarcodeDetectorResult[]>;
}

type BarcodeDetectorCtor = new (opts?: { formats?: string[] }) => BarcodeDetectorLike;

export const QrScannerModal: React.FC<QrScannerModalProps> = ({ open, onClose, onDetected }) => {
  const t = useAppStore((s) => s.t);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [cameraState, setCameraState] = useState<"idle" | "starting" | "active" | "unavailable">("idle");
  const [cameraError, setCameraError] = useState("");
  const [manualInput, setManualInput] = useState("");
  const detectedOnceRef = useRef(false);

  useEffect(() => {
    if (!open) {
      setCameraState("idle");
      setCameraError("");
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
      const w = globalThis as unknown as { BarcodeDetector?: BarcodeDetectorCtor };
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

        if (typeof w.BarcodeDetector !== "function") {
          setCameraState("unavailable");
          setCameraError("BarcodeDetector API unavailable");
          return;
        }

        const detector = new w.BarcodeDetector({ formats: ["qr_code"] });
        setCameraState("active");

        scanTimer = setInterval(() => {
          if (cancelled || detectedOnceRef.current) return;
          const v = videoRef.current;
          if (!v || v.readyState < 2) return;
          void detector
            .detect(v)
            .then((codes) => {
              if (cancelled || detectedOnceRef.current || !Array.isArray(codes)) return;
              for (const item of codes) {
                const raw = String(item.rawValue || "").trim();
                if (raw && parseQrPairingUri(raw)) {
                  detectedOnceRef.current = true;
                  cleanup();
                  onDetected(raw);
                  onClose();
                  return;
                }
              }
            })
            .catch(() => {
              // ignore transient frame decode errors
            });
        }, 280);
      } catch (err) {
        if (!cancelled) {
          setCameraState("unavailable");
          setCameraError(err instanceof Error ? err.message : String(err));
        }
      }
    };

    void startCamera();

    return () => {
      cancelled = true;
      cleanup();
    };
  }, [open, onClose, onDetected]);

  const handleManualSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = manualInput.trim();
    if (!trimmed) return;
    onDetected(trimmed);
    setManualInput("");
    onClose();
  };

  return (
    <Modal open={open} title={t("set.pair_qr_scanner_title")} onClose={onClose} maxWidthClass="max-w-md">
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
              <p>{t("set.pair_qr_camera_unavailable")}</p>
              {cameraError && <p className="text-[11px] font-mono text-slate-500">{cameraError}</p>}
            </div>
          )}
          {cameraState === "starting" && (
            <div className="absolute inset-0 flex items-center justify-center bg-slate-950/70 text-xs text-slate-300 gap-2">
              <QrCode className="w-4 h-4 animate-pulse text-bambu-400" />
              {t("common.loading")}
            </div>
          )}
        </div>

        <p className="text-xs text-slate-400 text-center">{t("set.pair_qr_camera_hint")}</p>

        <form onSubmit={handleManualSubmit} className="space-y-2.5 pt-2 border-t border-slate-200 dark:border-cockpit-border">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <Link2 className="w-3.5 h-3.5 text-sky-400" />
            <span>{t("set.pair_qr_paste_placeholder")}</span>
          </div>
          <input
            type="text"
            data-testid="input-qr-manual-link"
            value={manualInput}
            onChange={(e) => setManualInput(e.target.value)}
            placeholder="spoolpilot://pair?lan=http://192.168.1.50:8090&t=..."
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
              {t("set.pair_qr_claim_btn")}
            </button>
          </div>
        </form>
      </div>
    </Modal>
  );
};
