import { beforeAll, describe, expect, it } from "vitest";

// jsdom 的 window.crypto 没有 subtle；摘要计算在浏览器走 SubtleCrypto，测试补 Node webcrypto。
beforeAll(async () => {
  if (!globalThis.crypto?.subtle) {
    const specifier = "node:crypto";
    const { webcrypto } = (await import(specifier)) as { webcrypto: Crypto };
    Object.defineProperty(globalThis, "crypto", {
      value: webcrypto,
      configurable: true,
    });
  }
});
import {
  base64Decode,
  base64Encode,
  backendOpFor,
  convert,
  decodeEscapes,
  DEFAULT_CODEC_OPTIONS,
  detectCandidates,
  hexDecode,
  hexEncode,
  htmlDecode,
  htmlEncode,
  jsStringEncode,
  md5Hex,
  shaHex,
  textStats,
  unicodeEncode,
  urlDecode,
  urlEncode,
  type CodecOptions,
} from "./codecCore";

const opts = (patch: Partial<CodecOptions> = {}): CodecOptions => ({
  ...DEFAULT_CODEC_OPTIONS,
  ...patch,
});

describe("url codec", () => {
  it("decodes percent sequences and keeps plus literal by default", () => {
    expect(
      urlDecode("caf%C3%A9+%E4%B8%AD%E6%96%87", opts({ urlDecodePlus: false })),
    ).toBe("café+中文");
  });

  it("treats plus as space when enabled", () => {
    expect(urlDecode("a+b%20c", opts({ urlDecodePlus: true }))).toBe("a b c");
  });

  it("keeps malformed percent literal and replaces invalid bytes", () => {
    expect(urlDecode("100% sure %FF", opts())).toBe("100% sure �");
  });

  it("encodes with encodeURIComponent semantics and optional plus", () => {
    expect(urlEncode("a b/中文", opts())).toBe("a%20b%2F%E4%B8%AD%E6%96%87");
    expect(urlEncode("a b", opts({ urlEncodePlus: true }))).toBe("a+b");
  });
});

describe("unicode and js string escapes", () => {
  it("decodes \\uXXXX, surrogate pairs, \\u{...} and \\xXX", () => {
    expect(decodeEscapes(String.raw`\u4e2d\u6587`)).toBe("中文");
    expect(decodeEscapes(String.raw`\uD83D\uDE00`)).toBe("\u{1F600}");
    expect(decodeEscapes(String.raw`smile \u{1F600}`)).toBe("smile \u{1F600}");
    expect(decodeEscapes(String.raw`caf\xe9`)).toBe("café");
    expect(decodeEscapes(String.raw`a\/b\x41`)).toBe("a/bA");
  });

  it("keeps malformed and unknown escapes literal", () => {
    expect(decodeEscapes(String.raw`bad \uZZZZ path`)).toBe(
      String.raw`bad \uZZZZ path`,
    );
    expect(decodeEscapes(String.raw`C:\data\qfile`)).toBe(String.raw`C:\data\qfile`);
  });

  it("unicode encode round-trips through decode", () => {
    const raw = "中文\\test\n";
    const encoded = unicodeEncode(raw);
    expect(encoded).toBe(String.raw`\u4E2D\u6587\\test\n`);
    expect(decodeEscapes(encoded)).toBe(raw);
  });

  it("js string encode escapes quotes and <>&, round-trips", () => {
    const raw = 'say "hi" <b>\n中文';
    const encoded = jsStringEncode(raw, opts());
    expect(encoded).toBe('say \\"hi\\" \\u003Cb\\u003E\\n中文');
    expect(decodeEscapes(encoded)).toBe(raw);
    expect(jsStringEncode("中文", opts({ escapeNonAscii: true }))).toBe(
      String.raw`\u4E2D\u6587`,
    );
  });
});

describe("html entities", () => {
  it("encodes and decodes entities", () => {
    expect(htmlEncode('<a href="x">&</a>', opts())).toBe(
      "&lt;a href=&quot;x&quot;&gt;&amp;&lt;/a&gt;",
    );
    expect(htmlEncode("it's", opts({ htmlQuote: false }))).toBe("it's");
    expect(htmlDecode("Tom &amp; Jerry &lt;3 &#x4E2D; &#25991; &copy; &eacute;")).toBe(
      "Tom & Jerry <3 中 文 © é",
    );
    expect(htmlDecode("&unknown; kept")).toBe("&unknown; kept");
  });
});

describe("base64 codec", () => {
  it("round-trips UTF-8 and supports urlsafe alphabet", () => {
    const encoded = base64Encode("中文 hello", opts());
    expect(encoded).toBe("5Lit5paHIGhlbGxv");
    expect(base64Decode(encoded)).toBe("中文 hello");
    expect(base64Encode("???", opts({ base64Urlsafe: true }))).toBe("Pz8_");
    expect(base64Decode("Pz8_")).toBe("???");
    expect(base64Decode("5Lit5paHIGhlbGxv")).toBe("中文 hello");
  });

  it("rejects invalid payloads and non-UTF-8 results", () => {
    expect(() => base64Decode("!!!not-base64!!!")).toThrow(/Base64/);
    expect(() => base64Decode("//8=")).toThrow(/UTF-8/);
  });
});

describe("hex codec", () => {
  it("round-trips and tolerates spaces, \\x and 0x prefixes", () => {
    expect(hexEncode("中文", opts())).toBe("e4b8ade69687");
    expect(hexEncode("中文", opts({ hexSpace: true }))).toBe("e4 b8 ad e6 96 87");
    expect(hexDecode("e4b8ade69687")).toBe("中文");
    expect(hexDecode(String.raw`\xe4\xb8\xad`)).toBe("中");
    expect(hexDecode("0xE4 0xB8 0xAD")).toBe("中");
  });

  it("rejects malformed hex", () => {
    expect(() => hexDecode("abc")).toThrow(/奇数/);
    expect(() => hexDecode("zz")).toThrow(/十六进制/);
  });
});

describe("hashes", () => {
  it("md5 matches RFC 1321 vectors", () => {
    expect(md5Hex("")).toBe("d41d8cd98f00b204e9800998ecf8427e");
    expect(md5Hex("a")).toBe("0cc175b9c0f1b6a831c399e269772661");
    expect(md5Hex("abc")).toBe("900150983cd24fb0d6963f7d28e17f72");
    expect(md5Hex("abcdefghijklmnopqrstuvwxyz")).toBe(
      "c3fcd3d76192e4007dfb496cca67e13b",
    );
    expect(md5Hex("1234567890".repeat(8))).toBe("57edf4a22be3c955ac49da2e2107b67a");
  });

  it("sha-1 and sha-256 match known vectors", async () => {
    await expect(shaHex("abc", "SHA-256")).resolves.toBe(
      "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    );
    await expect(shaHex("abc", "SHA-1")).resolves.toBe(
      "a9993e364706816aba3e25717850c26c9cd0d89d",
    );
  });
});

describe("auto detection", () => {
  it("detects url and nested combined decoding", () => {
    const url = detectCandidates("%E4%B8%AD%E6%96%87");
    expect(url[0]?.value).toBe("中文");

    const nested = detectCandidates("%5Cu4E2D%5Cu6587");
    expect(nested[0]?.label).toBe("综合解码");
    expect(nested[0]?.value).toBe("中文");
  });

  it("returns no candidates for plain text", () => {
    expect(detectCandidates("中文测试")).toEqual([]);
    expect(detectCandidates("")).toEqual([]);
  });
});

describe("convert dispatch and backend op mapping", () => {
  it("maps modes to backend transform operators", () => {
    expect(backendOpFor("url", "decode")).toBe("url_decode");
    expect(backendOpFor("unicode", "encode")).toBe("unicode_encode");
    expect(backendOpFor("html", "decode")).toBe("html_decode");
    expect(backendOpFor("escape", "encode")).toBe("js_string_encode");
    expect(backendOpFor("base64", "decode")).toBe("base64_decode");
    expect(backendOpFor("hex", "decode")).toBeNull();
    expect(backendOpFor("auto", "decode")).toBeNull();
    expect(backendOpFor("hash", "encode")).toBeNull();
  });

  it("convert() dispatches and auto falls back to first candidate", () => {
    expect(convert("base64", "encode", "中文 hello", opts())).toBe("5Lit5paHIGhlbGxv");
    expect(convert("auto", "decode", "%E4%B8%AD%E6%96%87", opts())).toBe("中文");
    expect(() => convert("auto", "decode", "中文测试", opts())).toThrow(/自动识别/);
    expect(() => convert("hash", "encode", "abc", opts())).toThrow(/哈希/);
  });

  it("textStats counts code points and UTF-8 bytes", () => {
    expect(textStats("中文a")).toEqual({ chars: 3, bytes: 7 });
    expect(textStats("")).toEqual({ chars: 0, bytes: 0 });
  });
});
