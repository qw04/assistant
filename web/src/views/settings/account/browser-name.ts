const BROWSERS: [RegExp, string][] = [
  // Most say that they are Chrome or Safari too, so those come last.
  [/\bEdg(e|A|iOS)?\//, "Edge"],
  [/\b(OPR|OPT)\//, "Opera"],
  [/\bSamsungBrowser\//, "Samsung Internet"],
  [/\b(Firefox|FxiOS)\//, "Firefox"],
  [/\b(Chrome|CriOS)\//, "Chrome"],
  [/\bSafari\//, "Safari"],
];

const DEVICES: [RegExp, string][] = [
  [/\biPhone\b/, "iPhone"],
  [/\biPad\b/, "iPad"],
  [/\bAndroid\b/, "Android"],
  [/\bWindows\b/, "Windows"],
  [/\bMacintosh\b/, "Mac"], // an iPad says this too, unless it is set to ask for mobile pages
  [/\bLinux\b/, "Linux"],
];

/** Such as "Safari on iPhone", from what a browser says it is. */
export function browserName(saysItIs: string | null): string {
  const found = (names: [RegExp, string][]) => names.find(([sign]) => sign.test(saysItIs ?? ""));
  const browser = found(BROWSERS)?.[1] ?? "Unknown browser";
  const device = found(DEVICES)?.[1];
  return device === undefined ? browser : `${browser} on ${device}`;
}
