import type { Question } from "@cardwise/shared";
import type { AnswerValue } from "./state-machine.js";

export type MessageIntent = "back" | "restart" | "answer" | "unrecognized";

export function detectMessageIntent(text: string): MessageIntent {
  const normalized = normalize(text);
  if (/^(back|go back|previous|previous question|change my answer)$/.test(normalized) ||
    /\b(go back|previous question|change my answer)\b/.test(normalized)) {
    return "back";
  }
  if (/^(restart|start over|start again|reset|begin again)$/.test(normalized) ||
    /\b(restart|start over|start again|begin again)\b/.test(normalized)) {
    return "restart";
  }
  return "answer";
}

export function parseDeterministicAnswer(
  question: Question,
  text: string
): AnswerValue | null {
  const normalized = normalize(text);
  const exact = question.options.find(
    (option) => normalize(option.label) === normalized || normalize(option.value) === normalized
  );
  if (exact) {
    return exact.value;
  }

  if (question.type === "multi") {
    const matches = question.options.filter((option) => {
      const label = normalize(option.label);
      const value = normalize(option.value);
      return includesPhrase(normalized, label) || includesPhrase(normalized, value);
    });
    return matches.length ? matches.map((option) => option.value) : null;
  }

  if (question.type === "boolean") {
    if (/^(yes|yeah|yep|sure|i do|i shop online|regularly)$/.test(normalized)) {
      return "yes";
    }
    if (/^(no|nope|not really|i do not|i don't|never)$/.test(normalized)) {
      return "no";
    }
  }

  const amount = parseAmount(text);
  if (amount === null) {
    return null;
  }
  if (question.id === "income") {
    if (amount < 25000) return "under_25k";
    if (amount <= 50000) return "25k_50k";
    if (amount <= 100000) return "50k_100k";
    if (amount <= 200000) return "100k_200k";
    return "above_200k";
  }
  if (question.id === "monthly_spend") {
    if (amount < 10000) return "under_10k";
    if (amount <= 25000) return "10k_25k";
    if (amount <= 50000) return "25k_50k";
    if (amount <= 100000) return "50k_100k";
    return "above_100k";
  }
  return null;
}

function parseAmount(text: string): number | null {
  const match = text.match(
    /(?:₹|rs\.?\s*)?(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|lakhs?|lacs?|l)?\b/i
  );
  if (!match) {
    return null;
  }
  const number = Number(match[1].replace(/,/g, ""));
  if (!Number.isFinite(number)) {
    return null;
  }
  const unit = match[2]?.toLowerCase();
  if (unit === "k" || unit === "thousand") return number * 1000;
  if (unit === "l" || unit?.startsWith("lakh") || unit?.startsWith("lac")) {
    return number * 100000;
  }
  return number;
}

function includesPhrase(text: string, phrase: string): boolean {
  return phrase.length > 0 && (` ${text} `).includes(` ${phrase} `);
}

function normalize(value: string): string {
  return value
    .toLowerCase()
    .replace(/[’']/g, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim()
    .replace(/\s+/g, " ");
}
