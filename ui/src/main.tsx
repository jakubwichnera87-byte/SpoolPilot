import React from "react";
import { createRoot } from "react-dom/client";
import { registerAndroidBridgeCallbacks } from "./platform/androidBridge";
import { App } from "./App";
import "@fontsource-variable/manrope";
import "./index.css";

/**
 * Hardening #2: Register ALL window.* Android Java->JS callbacks SYNCHRONOUSLY
 * BEFORE createRoot(...) mounts React, buffering any early native events into
 * a FIFO queue that Zustand drains immediately upon boot().
 */
registerAndroidBridgeCallbacks();

const rootEl = document.getElementById("root");
if (rootEl) {
  createRoot(rootEl).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  );
}
