/** Keep a single PC/Pi dashboard subscription. Each new connection gets the server's current printer state. */
export function watchDashboard(open: () => WebSocket, receive: (event: MessageEvent) => void): () => void {
  let socket: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let failures = 0;
  let stopped = false;

  function retry() {
    if (stopped || timer !== null) return;
    const waits = [250, 750, 1500, 3000, 5000];
    const delay = waits[Math.min(failures++, waits.length - 1)];
    timer = setTimeout(connect, delay);
  }

  function connect() {
    if (timer !== null) clearTimeout(timer);
    timer = null;
    if (stopped || socket) return;
    try {
      const current = open();
      socket = current;
      let firstFrameAt: number | undefined;
      current.onmessage = event => {
        if (stopped || current !== socket) return;
        firstFrameAt ??= Date.now();
        receive(event);
      };
      current.onclose = event => {
        if (stopped || current !== socket) return;
        socket = null;
        if (firstFrameAt !== undefined) {
          failures = Date.now() - firstFrameAt >= 5000 ? 0 : Math.min(failures, 1);
        }
        // A server-side policy rejection needs the user to pair or sign in again.
        if (event.code !== 1008) retry();
      };
    } catch {
      socket = null;
      retry();
    }
  }

  function resume() {
    if (document.visibilityState === "visible" && !socket) connect();
  }

  window.addEventListener("online", connect);
  document.addEventListener("visibilitychange", resume);
  connect();
  return () => {
    stopped = true;
    window.removeEventListener("online", connect);
    document.removeEventListener("visibilitychange", resume);
    if (timer !== null) clearTimeout(timer);
    socket?.close();
    socket = null;
  };
}
