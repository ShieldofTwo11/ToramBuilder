/* Toram Build Studio portable share codes. Browser and Node compatible. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.ToramShare = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const PREFIX = "TBS1";
  const MAX_COMPRESSED_BYTES = 256000;
  const MAX_JSON_BYTES = 2000000;

  function sortJson(value) {
    if (Array.isArray(value)) return value.map(sortJson);
    if (value && typeof value === "object" && Object.getPrototypeOf(value) === Object.prototype) {
      const sorted = {};
      for (const key of Object.keys(value).sort()) sorted[key] = sortJson(value[key]);
      return sorted;
    }
    return value;
  }

  // Equivalent to Python: json.dumps(value, ensure_ascii=False, sort_keys=True,
  // separators=(",", ":")) for the JSON data types used by build snapshots.
  function stableStringify(value) {
    return JSON.stringify(sortJson(value));
  }

  function bytesToBase64Url(bytes) {
    let binary = "";
    for (let offset = 0; offset < bytes.length; offset += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
    }
    let encoded;
    if (typeof btoa === "function") encoded = btoa(binary);
    else if (typeof Buffer !== "undefined") encoded = Buffer.from(bytes).toString("base64");
    else throw new Error("This browser cannot encode share codes. Use JSON file export instead.");
    return encoded.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
  }

  function base64UrlToBytes(body) {
    if (!/^[A-Za-z0-9_-]+$/.test(body) || body.length % 4 === 1) {
      throw new Error("The share code contains invalid encoded data.");
    }
    const base64 = body.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - body.length % 4) % 4);
    try {
      if (typeof atob === "function") {
        const binary = atob(base64);
        const bytes = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
        return bytes;
      }
      if (typeof Buffer !== "undefined") return new Uint8Array(Buffer.from(base64, "base64"));
    } catch (_error) {
      throw new Error("The share code contains invalid encoded data.");
    }
    throw new Error("This browser cannot decode share codes. Use JSON file import instead.");
  }

  function cryptoProvider() {
    return typeof globalThis !== "undefined" ? globalThis.crypto : null;
  }

  function requireCodeSupport() {
    if (typeof CompressionStream !== "function" || typeof DecompressionStream !== "function") {
      throw new Error("Share codes need CompressionStream support in a modern browser. JSON file import and export still work.");
    }
    if (!cryptoProvider() || !cryptoProvider().subtle) {
      throw new Error("Share codes need Web Crypto on HTTPS or localhost. JSON file import and export still work.");
    }
  }

  async function compress(bytes) {
    const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate"));
    return new Uint8Array(await new Response(stream).arrayBuffer());
  }

  async function decompressBounded(bytes, maximum) {
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate"));
    const reader = stream.getReader();
    const chunks = [];
    let total = 0;
    try {
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        total += part.value.byteLength;
        if (total > maximum) {
          await reader.cancel();
          throw new Error("The decompressed build is too large.");
        }
        chunks.push(part.value);
      }
    } catch (error) {
      if (error && error.message === "The decompressed build is too large.") throw error;
      throw new Error("The share code contains invalid or incomplete compressed data.");
    }
    const result = new Uint8Array(total);
    let offset = 0;
    for (const chunk of chunks) {
      result.set(chunk, offset);
      offset += chunk.byteLength;
    }
    return result;
  }

  async function checksum(compressed) {
    const digest = await cryptoProvider().subtle.digest("SHA-256", compressed);
    return Array.from(new Uint8Array(digest).subarray(0, 5), function (byte) {
      return byte.toString(16).padStart(2, "0");
    }).join("").toUpperCase();
  }

  async function encodeShareCode(payload) {
    requireCodeSupport();
    const raw = new TextEncoder().encode(stableStringify(payload));
    if (raw.byteLength > MAX_JSON_BYTES) throw new Error("The build is too large for a share code.");
    const compressed = await compress(raw);
    if (compressed.byteLength > MAX_COMPRESSED_BYTES) {
      throw new Error("The compressed build is too large for a share code.");
    }
    return PREFIX + "." + bytesToBase64Url(compressed) + "." + (await checksum(compressed));
  }

  async function decodeShareCode(code) {
    requireCodeSupport();
    const compact = String(code || "").replace(/\s/g, "");
    const firstDot = compact.indexOf(".");
    const prefix = firstDot < 0 ? compact : compact.slice(0, firstDot);
    if (firstDot < 0 || prefix !== PREFIX) {
      throw new Error("Not a Toram Build Studio share code (expected TBS1).");
    }
    const remainder = compact.slice(firstDot + 1);
    const lastDot = remainder.lastIndexOf(".");
    const body = lastDot < 0 ? "" : remainder.slice(0, lastDot);
    const suppliedChecksum = lastDot < 0 ? "" : remainder.slice(lastDot + 1);
    if (lastDot < 0 || !body || !suppliedChecksum) throw new Error("The share code is incomplete.");
    if (body.length > Math.floor(MAX_COMPRESSED_BYTES * 4 / 3) + 8) {
      throw new Error("The share code is too large.");
    }
    const compressed = base64UrlToBytes(body);
    if (compressed.byteLength > MAX_COMPRESSED_BYTES) throw new Error("The share code is too large.");
    const actualChecksum = await checksum(compressed);
    if (suppliedChecksum.toUpperCase() !== actualChecksum) {
      throw new Error("The share code checksum does not match; it may be incomplete or changed.");
    }
    const raw = await decompressBounded(compressed, MAX_JSON_BYTES);
    let payload;
    try {
      payload = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(raw));
    } catch (_error) {
      throw new Error("The share code does not contain a valid build.");
    }
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
      throw new Error("The share code does not contain a build object.");
    }
    return payload;
  }

  function shareCodeSupport() {
    return {
      compression: typeof CompressionStream === "function" && typeof DecompressionStream === "function",
      crypto: Boolean(cryptoProvider() && cryptoProvider().subtle)
    };
  }

  return {
    PREFIX,
    MAX_COMPRESSED_BYTES,
    MAX_JSON_BYTES,
    stableStringify,
    encodeShareCode,
    decodeShareCode,
    shareCodeSupport
  };
});
