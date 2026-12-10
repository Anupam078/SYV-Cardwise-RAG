import { describe, expect, it } from "vitest";
import type { Question } from "@cardwise/shared";
import { buildApp } from "../src/app.js";
import type { Answers } from "../src/modules/questionnaire/state-machine.js";

interface GoldenFlow {
  persona: string;
  answers: Answers;
  expectedQuestions: number;
}

const flows: GoldenFlow[] = [
  {
    persona: "online path",
    answers: {
      income: "50k_100k",
      credit_score: "750_plus",
      monthly_spend: "25k_50k",
      online_shopper: "yes",
      platforms: ["amazon", "flipkart"],
      categories: ["groceries", "bills_utilities"],
      fee_tolerance: "up_to_500",
      upi_on_card: "no",
      emi: "sometimes",
      reward_pref: "cashback"
    },
    expectedQuestions: 10
  },
  {
    persona: "non-online path",
    answers: {
      income: "50k_100k",
      credit_score: "750_plus",
      monthly_spend: "25k_50k",
      online_shopper: "no",
      categories: ["fuel", "dining"],
      fee_tolerance: "up_to_500",
      upi_on_card: "no",
      emi: "never",
      reward_pref: "cashback"
    },
    expectedQuestions: 9
  }
];

describe("complete questionnaire flows", () => {
  it.each(flows)("completes the $persona path and returns recommendations", async (flow) => {
    const app = await buildApp({ logger: false });
    const created = await app.inject({ method: "POST", url: "/v1/sessions" });
    expect(created.statusCode, created.body).toBe(200);
    const session = created.json() as SessionResponse;
    let turn = session.turn;
    let questionCount = 0;

    while (turn.type === "question") {
      questionCount += 1;
      const question = turn.question;
      if (!question) throw new Error("Question turn lacked question data.");
      const value = flow.answers[question.id];
      if (value === undefined) throw new Error(`Missing answer for ${question.id}.`);
      const response = await app.inject({
        method: "POST",
        url: `/v1/sessions/${session.sessionId}/messages`,
        payload: { answer: { questionId: question.id, value } }
      });
      expect(response.statusCode).toBe(200);
      turn = (response.json() as SessionResponse).turn;
    }

    expect(turn.type).toBe("complete");
    expect(questionCount).toBe(flow.expectedQuestions);
    const recommendations = await app.inject({
      method: "GET",
      url: `/v1/sessions/${session.sessionId}/recommendations`
    });
    expect(recommendations.statusCode).toBe(200);
    expect(recommendations.json().results.length).toBeGreaterThan(0);
    expect(recommendations.json().results[0].applyUrl).toContain(
      `?sessionId=${session.sessionId}`
    );
    await app.close();
  });

  it("parses deterministic free text and clarifies when it cannot map text", async () => {
    const app = await buildApp({ logger: false });
    const created = await app.inject({ method: "POST", url: "/v1/sessions" });
    const { sessionId } = created.json() as SessionResponse;
    const parsed = await app.inject({
      method: "POST",
      url: `/v1/sessions/${sessionId}/messages`,
      payload: { text: "I earn about 40k" }
    });
    expect(parsed.statusCode).toBe(200);
    expect((parsed.json() as SessionResponse).turn.question?.id).toBe("credit_score");
    const restart = await app.inject({
      method: "POST",
      url: `/v1/sessions/${sessionId}/messages`,
      payload: { text: "start over" }
    });
    expect((restart.json() as SessionResponse).turn.question?.id).toBe("income");
    const clarify = await app.inject({
      method: "POST",
      url: `/v1/sessions/${sessionId}/messages`,
      payload: { text: "not sure what you mean" }
    });
    expect((clarify.json() as SessionResponse).turn.type).toBe("clarify");
    await app.close();
  });

  it("returns cards, request IDs, and a safe sample Apply redirect", async () => {
    const app = await buildApp({ logger: false });
    const cards = await app.inject({ method: "GET", url: "/v1/cards" });
    expect(cards.statusCode).toBe(200);
    expect(cards.headers["x-request-id"]).toBeTruthy();
    const redirect = await app.inject({
      method: "GET",
      url: "/v1/redirect/nova-everyday-free?sessionId=test"
    });
    expect(redirect.statusCode).toBe(302);
    expect(redirect.headers.location).toBe("https://example.com/apply/nova-everyday-free");
    await app.close();
  });
});

interface SessionResponse {
  sessionId: string;
  turn: {
    type: "question" | "clarify" | "complete";
    question?: Question;
  };
}

