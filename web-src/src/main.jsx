import { createRoot } from "react-dom/client";
import { ReactFlowProvider } from "@xyflow/react";

import "@fontsource/ibm-plex-sans/latin-400.css";
import "@fontsource/ibm-plex-sans/latin-500.css";
import "@fontsource/ibm-plex-sans/latin-600.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@xyflow/react/dist/style.css";
import "./styles.css";

import App from "./App.jsx";
import { loadGraph } from "./data.js";

const root = document.getElementById("root");

loadGraph()
  .then((data) => {
    createRoot(root).render(
      <ReactFlowProvider>
        <App data={data} />
      </ReactFlowProvider>,
    );
  })
  .catch(() => {
    root.className = "load-error";
    root.textContent = "No graph data found. Run `tremlo export`, then reload this page.";
  });
