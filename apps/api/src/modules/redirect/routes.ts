import type { ApiApp } from "../../app.js";
import type { CardRepository } from "../catalog/card-repository.js";
import { z } from "zod";

export function registerRedirectRoutes(app: ApiApp, repository: CardRepository): void {
  app.get<{ Params: { cardId: string }; Querystring: { sessionId?: string } }>(
    "/v1/redirect/:cardId",
    {
      schema: {
        params: z.object({ cardId: z.string().min(1) }),
        querystring: z.object({ sessionId: z.string().optional() })
      }
    },
    async (request, reply) => {
      const card = repository.findById(request.params.cardId);
      if (!card) {
        return reply.code(404).send({
          error: {
            code: "CARD_NOT_FOUND",
            message: "Card not found.",
            requestId: request.id
          }
        });
      }
      const destination = new URL(card.applyUrl);
      const allowedHosts = new Set(
        repository.findAll().map((entry) => new URL(entry.applyUrl).host)
      );
      if (destination.protocol !== "https:" || !allowedHosts.has(destination.host)) {
        throw new Error("The card's configured apply URL is not allowed.");
      }
      request.log.info({
        event: "card_apply_click",
        cardId: card.id,
        sessionId: request.query.sessionId ?? null
      });
      return reply.redirect(destination.toString(), 302);
    }
  );
}
