import fs from "node:fs";
import path from "node:path";
export function wards() {
  return Object.keys(JSON.parse(fs.readFileSync(path.join(process.cwd(), "councils.json"), "utf8"))).sort().map(code => {
    const ward = JSON.parse(
      fs.readFileSync(path.join(process.cwd(), code, "ward.json"), "utf8"),
    );
    if (
      ward.code !== code ||
      !/[区市町村]$/.test(ward.name) ||
      !ward.url.startsWith("https://")
    )
      throw Error(code);
    return ward;
  });
}
