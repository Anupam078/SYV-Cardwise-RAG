import Fastify from "fastify";
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import cors from "@fastify/cors";
import helmet from "@fastify/helmet";
import rateLimit from "@fastify/rate-limit";
import {
  CardCatalogueSchema,
  QuestionnaireSchema
} from "@cardwise/shared";
import {
  serializerCompiler,
  validatorCompiler,
  ZodTypeProvider
} from "fastify-type-provider-zod";
import { z } from "zod";
import { env } from "./config/env.js";
import { JsonCardRepository } from "./modules/catalog/card-repository.js";
import { registerCatalogRoutes } from "./modules/catalog/routes.js";
import { registerRedirectRoutes } from "./modules/redirect/routes.js";
import { MemorySessionStore } from "./modules/sessions/session-store.js";
import { registerSessionRoutes } from "./modules/sessions/routes.js";

function createServer(logger: boolean) {
  return Fastify({
    logger,
    genReqId: () => randomUUID()
  }).withTypeProvider<ZodTypeProvider>();
}

export type ApiApp = ReturnType<typeof createServer>;

export async function buildApp(options: { logger?: boolean } = {}) {
  const app = createServer(options.logger ?? true);

  app.setValidatorCompiler(validatorCompiler);
  app.setSerializerCompiler(serializerCompiler);

  await app.register(cors, { origin: env.corsOrigins });
  await app.register(helmet);
  await app.register(rateLimit, { max: 100, timeWindow: "1 minute" });

  app.addHook("onRequest", async (request, reply) => {
    reply.header("x-request-id", request.id);
  });

  app.setErrorHandler((error, request, reply) => {
    const statusCode =
      typeof error === "object" &&
      error !== null &&
      "statusCode" in error &&
      typeof error.statusCode === "number" &&
      error.statusCode >= 400
        ? error.statusCode
        : 500;
    const code = statusCode >= 400 && statusCode < 500 ? "INVALID_REQUEST" : "INTERNAL_ERROR";
    if (statusCode >= 500) {
      request.log.error(error);
    }
    return reply.code(statusCode).send({
      error: {
        code,
        message:
          statusCode >= 500
            ? "An unexpected error occurred."
            : error instanceof Error
              ? error.message
              : "Invalid request.",
        requestId: request.id
      }
    });
  });
  app.setNotFoundHandler((request, reply) => {
    return reply.code(404).send({
      error: {
        code: "NOT_FOUND",
        message: "Route not found.",
        requestId: request.id
      }
    });
  });

  const cards = CardCatalogueSchema.parse(
    JSON.parse(readFileSync(join(env.DATA_DIR, "cards.seed.json"), "utf8"))
  ).cards;
  const questionnaire = QuestionnaireSchema.parse(
    JSON.parse(readFileSync(join(env.DATA_DIR, "questionnaire.json"), "utf8"))
  );
  const repository = new JsonCardRepository(cards);
  const sessionStore = new MemorySessionStore();

  app.get(
    "/health",
    { schema: { response: { 200: z.object({ status: z.literal("ok") }) } } },
    async () => ({ status: "ok" as const })
  );
  app.get(
    "/ready",
    { schema: { response: { 200: z.object({ status: z.literal("ready") }) } } },
    async () => ({ status: "ready" as const })
  );

  registerCatalogRoutes(app, repository);
  registerRedirectRoutes(app, repository);
  registerSessionRoutes(app, { store: sessionStore, questionnaire, cards: repository });

  return app;
}
