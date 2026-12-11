// Demo-build flags. The demo's API (demoApi.js, with the recorded data) is loaded only when VITE_DEMO=1.
export const DEMO = import.meta.env.VITE_DEMO === "1";
export const REPO_URL = import.meta.env.VITE_REPO_URL || "https://github.com/";

export class LocalOnly extends Error {
  constructor(what = "This part") {
    super(`${what} runs on your own computer. Install the dashboard to use it.`);
    this.localOnly = true;
  }
}
