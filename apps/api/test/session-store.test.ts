import { describe, expect, it } from "vitest";
import { MemorySessionStore } from "../src/modules/sessions/session-store.js";
import { startQuestionnaire } from "../src/modules/questionnaire/state-machine.js";
import { questionnaire } from "./fixtures.js";

describe("in-memory session store", () => {
  it("expires stale sessions and evicts the oldest when full", () => {
    let now = 0;
    const store = new MemorySessionStore(100, 1, () => now);
    const first = store.create(startQuestionnaire(questionnaire));
    const second = store.create(startQuestionnaire(questionnaire));
    expect(store.get(first.id)).toBeUndefined();
    expect(store.get(second.id)).toBeDefined();
    now = 100;
    expect(store.get(second.id)).toBeUndefined();
  });
});
