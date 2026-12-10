import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { z } from "zod";

const moduleDirectory = fileURLToPath(new URL(".", import.meta.url));

const EnvSchema = z.object({
  PORT: z.coerce.number().int().positive().default(8080),
  DATA_DIR: z.string().optional().transform((value) => value?.trim() || undefined),
  CORS_ORIGINS: z.string().default("http://localhost:3000"),
  AI_ENABLED: z
    .enum(["true", "false"])
    .default("false")
    .transform((value) => value === "true")
});

const parsed = EnvSchema.parse(process.env);

export const env = {
  ...parsed,
  DATA_DIR: parsed.DATA_DIR ?? resolve(moduleDirectory, "../../../../data"),
  corsOrigins: parsed.CORS_ORIGINS.split(",")
    .map((origin) => origin.trim())
    .filter(Boolean)
};
