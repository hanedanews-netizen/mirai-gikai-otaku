import fs from "node:fs";
import path from "node:path";
export function wards() {
  return Array.from({ length: 23 }, (_, i) => {
    const code = String(13101 + i);
    const ward = JSON.parse(
      fs.readFileSync(path.join(process.cwd(), code, "ward.json"), "utf8"),
    );
    if (
      ward.code !== code ||
      !ward.name.endsWith("区") ||
      !ward.url.startsWith("https://")
    )
      throw Error(code);
    return ward;
  });
}
