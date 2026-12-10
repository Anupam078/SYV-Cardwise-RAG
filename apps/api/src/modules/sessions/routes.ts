import {
  ApiErrorSchema,
  QuestionSchema,
  RecommendationResultSchema
} from "@cardwise/shared";
import type { ApiApp } from "../../app.js";
import type { CardRepository } from "../catalog/card-repository.js";
import { recommend } from "../recommendation/engine.js";
import { detectMessageIntent, parseDeterministicAnswer } from "../questionnaire/parser.js";
import {
  getQuestion,
  goBack,
  questionProgress,
  startQuestionnaire,
  submitAnswer
} from "../questionnaire/state-machine.js";
import type { Questionnaire } from "@cardwise/shared";
import type { Session, SessionStore } from "./session-store.js";
import { z } from "zod";

const TurnSchema = z.object({
  type: z.enum(["question", "clarify", "complete"]),
  botMessage: z.string(),
  question: QuestionSchema.optional(),
  progress: z.object({ current: z.number().int().nonnegative(), total: z.number().int().positive() })
});

const AnswerRequestSchema = z.object({
  questionId: z.string().min(1),
  value: z.union([z.string().min(1), z.array(z.string().min(1)).min(1)])
});

const MessageRequestSchema = z
  .object({
    answer: AnswerRequestSchema.optional(),
    text: z.string().trim().min(1).max(1000).optional()
  })
  .strict()
  .refine((body) => (body.answer === undefined) !== (body.text === undefined), {
    message: "Provide exactly one of answer or text."
  });

const SessionTurnSchema = z.object({
  sessionId: z.string(),
  turn: TurnSchema
});
const EmptyBodySchema = z.object({}).strict().nullable().optional();

export function registerSessionRoutes(
  app: ApiApp,
  dependencies: {
    store: SessionStore;
    questionnaire: Questionnaire;
    cards: CardRepository;
  }
): void {
  const { store, questionnaire, cards } = dependencies;

  app.post(
    "/v1/sessions",
    {
      schema: {
        body: EmptyBodySchema,
        response: { 200: SessionTurnSchema }
      }
    },
    async () => {
      const session = store.create(startQuestionnaire(questionnaire));
      return { sessionId: session.id, turn: turnFor(session, questionnaire) };
    }
  );

  app.post<{
    Params: { id: string };
    Body: z.infer<typeof MessageRequestSchema>;
  }>(
    "/v1/sessions/:id/messages",
    {
      schema: {
        params: z.object({ id: z.string().uuid() }),
        body: MessageRequestSchema,
        response: {
          200: SessionTurnSchema,
          400: ApiErrorSchema,
          404: ApiErrorSchema
        }
      }
    },
    async (request, reply) => {
      const session = store.get(request.params.id);
      if (!session) {
        return reply.code(404).send(errorBody(request.id, "SESSION_NOT_FOUND", "Session not found."));
      }

      if (session.state.status === "complete") {
        return { sessionId: session.id, turn: turnFor(session, questionnaire) };
      }

      if (request.body.text !== undefined) {
        const intent = detectMessageIntent(request.body.text);
        if (intent === "back") {
          session.state = goBack(questionnaire, session.state);
          store.save(session);
          return { sessionId: session.id, turn: turnFor(session, questionnaire) };
        }
        if (intent === "restart") {
          session.state = startQuestionnaire(questionnaire);
          store.save(session);
          return { sessionId: session.id, turn: turnFor(session, questionnaire) };
        }

        const question = getQuestion(questionnaire, session.state.currentQuestionId);
        const parsed = question ? parseDeterministicAnswer(question, request.body.text) : null;
        if (question && parsed === null) {
          return {
            sessionId: session.id,
            turn: {
              type: "clarify" as const,
              botMessage: "I couldn't map that to an option. Please choose one of these answers.",
              question,
              progress: questionProgress(questionnaire, session.state)
            }
          };
        }
        if (!question || parsed === null) {
          return reply.code(400).send(errorBody(request.id, "INVALID_ANSWER", "That answer could not be used."));
        }
        const result = submitAnswer(questionnaire, session.state, question.id, parsed);
        if (!result.ok) {
          return reply.code(400).send(errorBody(request.id, result.code, result.message));
        }
        session.state = result.state;
      } else {
        const answer = request.body.answer;
        if (!answer) {
          return reply.code(400).send(
            errorBody(request.id, "INVALID_ANSWER", "Provide a structured answer or free text.")
          );
        }
        const result = submitAnswer(
          questionnaire,
          session.state,
          answer.questionId,
          answer.value
        );
        if (!result.ok) {
          return reply.code(400).send(errorBody(request.id, result.code, result.message));
        }
        session.state = result.state;
      }

      store.save(session);
      return { sessionId: session.id, turn: turnFor(session, questionnaire) };
    }
  );

  app.post<{ Params: { id: string } }>(
    "/v1/sessions/:id/back",
    {
      schema: {
        params: z.object({ id: z.string().uuid() }),
        body: EmptyBodySchema,
        response: { 200: SessionTurnSchema, 404: ApiErrorSchema }
      }
    },
    async (request, reply) => {
      const session = store.get(request.params.id);
      if (!session) {
        return reply.code(404).send(errorBody(request.id, "SESSION_NOT_FOUND", "Session not found."));
      }
      session.state = goBack(questionnaire, session.state);
      store.save(session);
      return { sessionId: session.id, turn: turnFor(session, questionnaire) };
    }
  );

  app.get<{ Params: { id: string } }>(
    "/v1/sessions/:id/recommendations",
    {
      schema: {
        params: z.object({ id: z.string().uuid() }),
        response: {
          200: RecommendationResultSchema,
          404: ApiErrorSchema,
          409: ApiErrorSchema
        }
      }
    },
    async (request, reply) => {
      const session = store.get(request.params.id);
      if (!session) {
        return reply.code(404).send(errorBody(request.id, "SESSION_NOT_FOUND", "Session not found."));
      }
      if (session.state.status !== "complete") {
        return reply.code(409).send(
          errorBody(request.id, "QUESTIONNAIRE_INCOMPLETE", "Answer all required questions first.")
        );
      }
      const result = recommend(session.state.answers, cards.findAll(), questionnaire);
      return {
        ...result,
        results: result.results.map((card) => ({
          ...card,
          applyUrl: `/v1/redirect/${card.cardId}?sessionId=${encodeURIComponent(session.id)}`
        }))
      };
    }
  );
}

function turnFor(session: Session, questionnaire: Questionnaire) {
  const progress = questionProgress(questionnaire, session.state);
  const question = getQuestion(questionnaire, session.state.currentQuestionId);
  if (!question) {
    return {
      type: "complete" as const,
      botMessage: "Your answers are complete. Here are the best matches from our sample catalogue.",
      progress
    };
  }
  return {
    type: "question" as const,
    botMessage: question.text,
    question,
    progress
  };
}

function errorBody(requestId: string, code: string, message: string) {
  return { error: { code, message, requestId } };
}
