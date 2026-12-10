import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import type { Answers } from "../src/modules/questionnaire/state-machine.js";
import { recommend } from "../src/modules/recommendation/engine.js";
import { cards, questionnaire } from "./fixtures.js";

interface GoldenPersona {
  persona: string;
  answers: Answers;
  expectedTop3: Array<{ cardId: string; score: number; netAnnualValueRs: number }>;
}

interface GoldenFile {
  scoreTolerance: number;
  personas: GoldenPersona[];
}

const golden = JSON.parse(
  readFileSync(resolve(import.meta.dirname, "../../../data/personas.golden.json"), "utf8")
) as GoldenFile;

describe("recommendation golden personas", () => {
  it.each(golden.personas)("$persona matches its top cards and scores", (persona) => {
    const result = recommend(persona.answers, cards, questionnaire);
    expect(result.results.map((card) => card.cardId)).toEqual(
      persona.expectedTop3.map((card) => card.cardId)
    );
    for (const [index, expected] of persona.expectedTop3.entries()) {
      expect(Math.abs(result.results[index].score - expected.score)).toBeLessThanOrEqual(
        golden.scoreTolerance
      );
      expect(result.results[index].estimatedNetAnnualValueRs).toBe(expected.netAnnualValueRs);
    }
  });
});
