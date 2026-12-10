import { describe, expect, it } from "vitest";
import { detectMessageIntent, parseDeterministicAnswer } from "../src/modules/questionnaire/parser.js";
import {
  goBack,
  startQuestionnaire,
  submitAnswer
} from "../src/modules/questionnaire/state-machine.js";
import { questionnaire } from "./fixtures.js";

describe("deterministic questionnaire parsing", () => {
  const income = questionnaire.questions.find((question) => question.id === "income");
  if (!income) throw new Error("Missing income question fixture.");

  it.each([
    ["I make about 40k", "25k_50k"],
    ["₹40,000 per month", "25k_50k"],
    ["around 1 lakh monthly", "50k_100k"]
  ])("maps %s into the configured income band", (text, value) => {
    expect(parseDeterministicAnswer(income, text)).toBe(value);
  });

  it("parses an option label and multi-select values", () => {
    const fee = questionnaire.questions.find((question) => question.id === "fee_tolerance");
    const categories = questionnaire.questions.find((question) => question.id === "categories");
    if (!fee || !categories) throw new Error("Missing questionnaire fixture.");
    expect(parseDeterministicAnswer(fee, "Up to ₹500 is fine")).toBe("up_to_500");
    expect(parseDeterministicAnswer(categories, "mostly fuel and groceries")).toEqual([
      "fuel",
      "groceries"
    ]);
  });

  it("recognizes back and restart messages", () => {
    expect(detectMessageIntent("Could we go back to the last question?")).toBe("back");
    expect(detectMessageIntent("Please start over")).toBe("restart");
    expect(detectMessageIntent("Please restart")).toBe("restart");
  });
});

describe("questionnaire state machine", () => {
  it("drops answers to dependent questions when their condition no longer holds", () => {
    let state = startQuestionnaire(questionnaire);
    const online = submitAnswer(questionnaire, state, "income", "50k_100k");
    expect(online.ok).toBe(true);
    if (!online.ok) return;
    state = online.state;
    const score = submitAnswer(questionnaire, state, "credit_score", "750_plus");
    if (!score.ok) throw new Error(score.message);
    state = score.state;
    const spend = submitAnswer(questionnaire, state, "monthly_spend", "25k_50k");
    if (!spend.ok) throw new Error(spend.message);
    state = spend.state;
    const yes = submitAnswer(questionnaire, state, "online_shopper", "yes");
    if (!yes.ok) throw new Error(yes.message);
    state = yes.state;
    const platform = submitAnswer(questionnaire, state, "platforms", ["amazon"]);
    if (!platform.ok) throw new Error(platform.message);
    state = platform.state;

    const changed = submitAnswer(questionnaire, state, "online_shopper", "no");
    if (!changed.ok) throw new Error(changed.message);
    expect(changed.state.answers.platforms).toBeUndefined();
    expect(changed.state.currentQuestionId).toBe("categories");
  });

  it("backs up one answered question and rejects answers to future questions", () => {
    const initial = startQuestionnaire(questionnaire);
    expect(
      submitAnswer(questionnaire, initial, "credit_score", "750_plus")
    ).toMatchObject({ ok: false, code: "QUESTION_NOT_CURRENT" });
    const submitted = submitAnswer(questionnaire, initial, "income", "under_25k");
    if (!submitted.ok) throw new Error(submitted.message);
    expect(goBack(questionnaire, submitted.state).currentQuestionId).toBe("income");
  });
});
