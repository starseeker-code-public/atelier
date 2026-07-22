// Regenerate src/schema.d.ts from the FastAPI app's OpenAPI document.
// Usage: npm run generate -w @atelier/api-types  (requires uv + the api venv)
import { execSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const apiDir = join(here, "..", "..", "api");

const openapi = execSync(
  `uv run python -c "import json; from atelier.main import app; print(json.dumps(app.openapi()))"`,
  { cwd: apiDir, encoding: "utf8", env: { ...process.env, SECRET_KEY: "typegen" } },
);
writeFileSync(join(here, "openapi.json"), openapi);
execSync(`npx openapi-typescript ${join(here, "openapi.json")} -o ${join(here, "src", "schema.d.ts")}`, {
  stdio: "inherit",
});
console.log("api-types regenerated");
