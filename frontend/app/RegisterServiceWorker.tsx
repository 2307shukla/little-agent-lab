"use client";

import { useEffect } from "react";

/** Registers /sw.js so the app can be installed on a phone. Browsers only allow this on
 * https (with a trusted certificate) or on localhost; elsewhere it silently does nothing. */
export default function RegisterServiceWorker() {
  useEffect(() => {
    if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
    navigator.serviceWorker.register("/sw.js").catch(() => {
      // e.g. the gateway certificate is not trusted yet: the app still works in the browser.
    });
  }, []);
  return null;
}
