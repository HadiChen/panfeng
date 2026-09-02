import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");
const document = JSON.parse(
  fs.readFileSync(path.join(root, "openapi.json"), "utf8"),
);

const ref = (value) => {
  const match = value?.$ref?.match(/^#\/components\/schemas\/(.+)$/);
  return match ? `components["schemas"]["${match[1]}"]` : null;
};

function typeOf(schema) {
  const reference = ref(schema);
  if (reference) return reference;
  if (!schema) return "unknown";
  if (schema.const !== undefined) return JSON.stringify(schema.const);
  if (schema.enum)
    return schema.enum.map((value) => JSON.stringify(value)).join(" | ");
  if (schema.allOf) return schema.allOf.map(typeOf).join(" & ");
  if (schema.anyOf) return schema.anyOf.map(typeOf).join(" | ");
  if (schema.oneOf) return schema.oneOf.map(typeOf).join(" | ");
  if (Array.isArray(schema.type))
    return schema.type
      .map((value) => typeOf({ ...schema, type: value }))
      .join(" | ");
  if (schema.type === "array") return `Array<${typeOf(schema.items)}>`;
  if (
    schema.type === "object" ||
    schema.properties ||
    schema.additionalProperties
  ) {
    const additionalType =
      schema.additionalProperties === true
        ? "unknown"
        : schema.additionalProperties
          ? typeOf(schema.additionalProperties)
          : null;
    if (!schema.properties)
      return additionalType
        ? `{ [key: string]: ${additionalType} }`
        : "Record<string, never>";
    const required = new Set(schema.required ?? []);
    const fields = Object.entries(schema.properties).map(
      ([key, value]) =>
        `\n    ${JSON.stringify(key)}${required.has(key) ? "" : "?"}: ${typeOf(value)};`,
    );
    if (additionalType) fields.push(`\n    [key: string]: ${additionalType};`);
    return `{${fields.join("")}\n  }`;
  }
  if (schema.type === "integer" || schema.type === "number") return "number";
  if (schema.type === "boolean") return "boolean";
  if (schema.type === "string") return "string";
  if (schema.type === "null") return "null";
  return "unknown";
}

const schemas = Object.entries(document.components?.schemas ?? {}).map(
  ([name, schema]) => `    ${name}: ${typeOf(schema)};`,
);
const paths = Object.keys(document.paths ?? {}).map(
  (route) => `    ${JSON.stringify(route)}: { get: unknown; };`,
);
const output = `/** Generated from openapi.json by scripts/generate-api-types.mjs. */\n\nexport interface components {\n  schemas: {\n${schemas.join("\n")}\n  };\n}\n\nexport interface paths {\n${paths.join("\n")}\n}\n`;
const destination =
  process.env.PANFENG_API_TYPES_OUTPUT ??
  path.join(root, "src/api/schema.d.ts");
fs.mkdirSync(path.dirname(destination), { recursive: true });
fs.writeFileSync(destination, output, "utf8");

const biomeBinary = path.join(root, "node_modules", ".bin", "biome");
if (!fs.existsSync(biomeBinary)) {
  throw new Error("Biome is required to format generated API types");
}
const formatResult = spawnSync(
  biomeBinary,
  ["format", "--write", destination],
  {
    cwd: root,
    encoding: "utf8",
  },
);
if (formatResult.status !== 0) {
  throw new Error(
    formatResult.stderr || "Biome failed to format generated API types",
  );
}
