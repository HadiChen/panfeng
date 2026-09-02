import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const temp = fs.mkdtempSync(path.join(os.tmpdir(), "panfeng-api-types-"));
try {
  const generated = path.join(temp, "schema.d.ts");
  const result = spawnSync(
    process.execPath,
    [path.join(root, "scripts/generate-api-types.mjs")],
    {
      cwd: root,
      env: { ...process.env, PANFENG_API_TYPES_OUTPUT: generated },
      encoding: "utf8",
    },
  );
  if (result.status !== 0)
    throw new Error(result.stderr || "API type generation failed");
  const checkedInPath =
    process.env.PANFENG_API_TYPES_CHECKED_IN ??
    path.join(root, "src/api/schema.d.ts");
  const checkedIn = fs.readFileSync(checkedInPath, "utf8");
  const candidate = fs.readFileSync(generated, "utf8");
  const semanticContracts = [
    "report_id: string;",
    "next_cursor?: string | null;",
    "reason?: string | null;",
    "[key: string]: unknown;",
  ];
  for (const contract of semanticContracts) {
    if (!candidate.includes(contract)) {
      console.error(`Generated API types lost required contract: ${contract}`);
      process.exitCode = 1;
    }
  }
  if (checkedIn !== candidate) {
    console.error("Generated API types are stale. Run pnpm run api:types.");
    process.exitCode = 1;
  }
} finally {
  fs.rmSync(temp, { recursive: true, force: true });
}
