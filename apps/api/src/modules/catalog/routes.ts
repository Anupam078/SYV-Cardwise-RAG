import { CardSchema, type Card } from "@cardwise/shared";
import type { ApiApp } from "../../app.js";
import type { CardRepository } from "./card-repository.js";
import { z } from "zod";

export function registerCatalogRoutes(app: ApiApp, repository: CardRepository): void {
  app.get(
    "/v1/cards",
    { schema: { response: { 200: z.array(CardSchema) } } },
    async () => repository.findAll()
  );
  app.get<{ Params: { id: string } }>(
    "/v1/cards/:id",
    {
      schema: {
        params: z.object({ id: z.string().min(1) }),
        response: { 200: CardSchema, 404: z.object({ error: z.object({ code: z.string(), message: z.string(), requestId: z.string() }) }) }
      }
    },
    async (request, reply): Promise<Card | object> => {
      const card = repository.findById(request.params.id);
      if (!card) {
        return reply.code(404).send({
          error: {
            code: "CARD_NOT_FOUND",
            message: "Card not found.",
            requestId: request.id
          }
        });
      }
      return card;
    }
  );
}
