"use strict";

/**
 * Elgato Stream Deck SDK v2 Entry Point (`bin/plugin.js`) for SpoolPilot v8.1.0 (`com.spoolpilot.sdPlugin`).
 * Invoked by Stream Deck host with:
 *   node bin/plugin.js -port <PORT> -pluginUUID <UUID> -registerEvent <EVENT> -info <JSON>
 */

const { SpoolPilotStreamDeckPlugin } = require("./core");

function parseStreamDeckArgs(argv) {
  const out = {
    port: null,
    pluginUUID: "",
    registerEvent: "registerPlugin",
    info: null,
  };
  for (let i = 2; i < argv.length; i++) {
    const flag = argv[i];
    const val = argv[i + 1];
    if (flag === "-port" && val) {
      out.port = parseInt(val, 10);
      i++;
    } else if (flag === "-pluginUUID" && val) {
      out.pluginUUID = val;
      i++;
    } else if (flag === "-registerEvent" && val) {
      out.registerEvent = val;
      i++;
    } else if (flag === "-info" && val) {
      try {
        out.info = JSON.parse(val);
      } catch (_) {
        out.info = val;
      }
      i++;
    }
  }
  return out;
}

if (require.main === module) {
  const cli = parseStreamDeckArgs(process.argv);
  if (!cli.port || !cli.pluginUUID) {
    process.stderr.write("SpoolPilot Stream Deck Plugin: missing -port or -pluginUUID CLI arguments.\n");
    process.exit(1);
  }

  const plugin = new SpoolPilotStreamDeckPlugin({
    port: cli.port,
    pluginUUID: cli.pluginUUID,
    registerEvent: cli.registerEvent,
  });
  plugin.start();

  const cleanExit = () => {
    plugin.stop();
    process.exit(0);
  };
  process.on("SIGINT", cleanExit);
  process.on("SIGTERM", cleanExit);
}

module.exports = { parseStreamDeckArgs };
