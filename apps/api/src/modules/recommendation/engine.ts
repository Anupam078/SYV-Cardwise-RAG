import type { Card, Question, Questionnaire } from "@cardwise/shared";
import type { Answers, AnswerValue } from "../questionnaire/state-machine.js";
import {
  DEFAULT_FEE_SCORE_BASELINE,
  ENGINE_VERSION,
  OFFLINE_CATEGORY_SHARE,
  ONLINE_CATEGORY_SHARE,
  ONLINE_SHARE,
  TOP_RESULTS
} from "./constants.js";

export interface RecommendationBreakdown {
  label: string;
  amountRs: number;
}

export interface Recommendation {
  cardId: string;
  name: string;
  issuer: string;
  network: string;
  rank: number;
  score: number;
  fees: { joining: number; annual: number; effectiveAnnual: number };
  estimatedAnnualBenefitRs: number;
  estimatedNetAnnualValueRs: number;
  breakdown: RecommendationBreakdown[];
  scoreParts: {
    value: number;
    feeFit: number;
    rewardTypeFit: number;
    featureFit: number;
    eligibilityMargin: number;
  };
  reasons: string[];
  caveats: string[];
  cashbackHighlights: string[];
  confidence: "high" | "medium" | "low";
  applyUrl: string;
  isSample: boolean;
}

export interface RecommendationResult {
  engineVersion: string;
  closestMatches: boolean;
  disclaimer: string;
  results: Recommendation[];
}

interface ScoredCandidate {
  card: Card;
  benefit: number;
  netValue: number;
  effectiveFee: number;
  feeEligible: boolean;
  incomeMargin: number;
  creditMargin: number;
  unknownCreditScore: boolean;
  breakdown: RecommendationBreakdown[];
}

export function recommend(
  answers: Answers,
  cards: Card[],
  questionnaire: Questionnaire
): RecommendationResult {
  const spendOption = selectedOption(questionnaire, "monthly_spend", answers.monthly_spend);
  const incomeOption = selectedOption(questionnaire, "income", answers.income);
  const scoreOption = selectedOption(questionnaire, "credit_score", answers.credit_score);
  const feeOption = selectedOption(questionnaire, "fee_tolerance", answers.fee_tolerance);
  const monthlySpend = spendOption.midpoint;
  const maxFee = feeOption.maxFee ?? null;
  const candidates: ScoredCandidate[] = [];

  if (monthlySpend === undefined) {
    throw new Error("The monthly spend option is missing its midpoint.");
  }

  for (const card of cards) {
    const incomeMinimum = incomeOption.min;
    if (incomeOption.max !== null && incomeOption.max !== undefined &&
      incomeOption.max < card.eligibility.minMonthlyIncome) {
      continue;
    }

    const isNewToCredit = scoreOption.value === "new_to_credit";
    const unknownCreditScore =
      scoreOption.value === "dont_know" || scoreOption.min === null || scoreOption.min === undefined;
    if (isNewToCredit && card.eligibility.minCreditScore !== 0) {
      continue;
    }
    if (
      !isNewToCredit &&
      !unknownCreditScore &&
      scoreOption.max !== null &&
      scoreOption.max !== undefined &&
      scoreOption.max < card.eligibility.minCreditScore
    ) {
      continue;
    }
    if (incomeMinimum === null || incomeMinimum === undefined) {
      throw new Error("The income option is missing its minimum.");
    }

    const incomeMargin = incomeMinimum >= 1.5 * card.eligibility.minMonthlyIncome
      ? 10
      : incomeMinimum >= card.eligibility.minMonthlyIncome
        ? 7
        : 3;
    const creditMargin = isNewToCredit
      ? 10
      : unknownCreditScore
        ? 3
        : scoreOption.min! >= card.eligibility.minCreditScore + 50
          ? 10
          : scoreOption.min! >= card.eligibility.minCreditScore
            ? 7
            : 3;
    const calculation = calculateBenefit(answers, card, monthlySpend);
    const effectiveFee =
      card.fees.annualWaiverSpend !== null &&
      monthlySpend * 12 >= card.fees.annualWaiverSpend
        ? 0
        : card.fees.annual;
    const feeEligible =
      maxFee === null || (card.fees.joining <= maxFee && effectiveFee <= maxFee);

    candidates.push({
      card,
      benefit: calculation.benefit,
      netValue: calculation.benefit - effectiveFee,
      effectiveFee,
      feeEligible,
      incomeMargin,
      creditMargin,
      unknownCreditScore,
      breakdown: calculation.breakdown
    });
  }

  const feeEligible = candidates.filter((candidate) => candidate.feeEligible);
  const feeRelaxed = candidates.filter((candidate) => !candidate.feeEligible);
  const useFeeRelaxed = feeEligible.length < TOP_RESULTS && feeRelaxed.length > 0;
  const scorePool = useFeeRelaxed ? [...feeEligible, ...feeRelaxed] : feeEligible;
  const maxNetValue = Math.max(0, ...feeEligible.map((candidate) => candidate.netValue));
  const feeBaseline = maxFee || DEFAULT_FEE_SCORE_BASELINE;
  const results = scorePool
    .map((candidate) => ({
      candidate,
      recommendation: toRecommendation(candidate, maxNetValue, feeBaseline, answers, useFeeRelaxed)
    }))
    .sort(
      (left, right) =>
        right.recommendation.score - left.recommendation.score ||
        right.candidate.netValue - left.candidate.netValue ||
        left.recommendation.cardId.localeCompare(right.recommendation.cardId)
    )
    .slice(0, TOP_RESULTS)
    .map(({ recommendation }, index) => ({ ...recommendation, rank: index + 1 }));

  return {
    engineVersion: ENGINE_VERSION,
    closestMatches: useFeeRelaxed && results.some((result) =>
      feeRelaxed.some((candidate) => candidate.card.id === result.cardId)
    ),
    disclaimer: "Estimates use fictional sample data and are not an offer or approval guarantee.",
    results
  };
}

function calculateBenefit(
  answers: Answers,
  card: Card,
  monthlySpend: number
): { benefit: number; breakdown: RecommendationBreakdown[] } {
  const online = answers.online_shopper === "yes";
  const platforms = online ? asArray(answers.platforms) : [];
  const categories = asArray(answers.categories);
  const upiShare = answers.upi_on_card === "yes" ? 0.15 : answers.upi_on_card === "maybe" ? 0.1 : 0;
  const categoryShare = online ? ONLINE_CATEGORY_SHARE : OFFLINE_CATEGORY_SHARE;
  const platformSpend = platforms.length ? (monthlySpend * ONLINE_SHARE) / platforms.length : 0;
  const categorySpend = (monthlySpend * categoryShare) / categories.length;
  const monthlyBreakdown: RecommendationBreakdown[] = [];
  let total = 0;

  const platformRates = new Map(card.rewards.platformRates.map((rate) => [rate.platform, rate]));
  for (const platform of platforms) {
    const rate = platformRates.get(platform);
    const monthlyReward = applyMonthlyCap(
      platformSpend,
      rate?.ratePct ?? card.rewards.baseRatePct,
      rate?.monthlyCapRs ?? null,
      card.rewards.baseRatePct
    );
    total += monthlyReward;
    monthlyBreakdown.push({ label: platformLabel(platform), amountRs: monthlyReward * 12 });
  }

  const categoryRates = new Map(card.rewards.categoryRates.map((rate) => [rate.category, rate]));
  for (const category of categories) {
    const rate = categoryRates.get(category);
    const monthlyReward = applyMonthlyCap(
      categorySpend,
      rate?.ratePct ?? card.rewards.baseRatePct,
      rate?.monthlyCapRs ?? null,
      card.rewards.baseRatePct
    );
    total += monthlyReward;
    monthlyBreakdown.push({ label: categoryLabel(category), amountRs: monthlyReward * 12 });
  }

  const usedShare = (platforms.length ? ONLINE_SHARE : 0) + categoryShare + upiShare;
  const remainder = monthlySpend * Math.max(0, 1 - usedShare);
  const baseReward = (remainder * card.rewards.baseRatePct) / 100;
  total += baseReward;
  monthlyBreakdown.push({ label: "Other spends", amountRs: baseReward * 12 });

  if (upiShare > 0 && card.features.upiEnabled && card.rewards.upiRatePct !== null) {
    const upiReward = (monthlySpend * upiShare * card.rewards.upiRatePct) / 100;
    total += upiReward;
    monthlyBreakdown.push({ label: "UPI spends", amountRs: upiReward * 12 });
  }

  return {
    benefit: total * 12,
    breakdown: monthlyBreakdown.map((item) => ({
      ...item,
      amountRs: roundInteger(item.amountRs)
    }))
  };
}

function applyMonthlyCap(
  spend: number,
  ratePct: number,
  capRs: number | null,
  baseRatePct: number
): number {
  if (capRs === null) {
    return (spend * ratePct) / 100;
  }
  const cappedSpend = (capRs * 100) / ratePct;
  return spend <= cappedSpend
    ? (spend * ratePct) / 100
    : capRs + ((spend - cappedSpend) * baseRatePct) / 100;
}

function toRecommendation(
  candidate: ScoredCandidate,
  maxNetValue: number,
  feeBaseline: number,
  answers: Answers,
  hasFeeRelaxed: boolean
): Recommendation {
  const { card } = candidate;
  const value = maxNetValue > 0
    ? 45 * Math.max(0, Math.min(1, candidate.netValue / maxNetValue))
    : 0;
  const fee = Math.max(card.fees.joining, candidate.effectiveFee);
  const feeFit = 15 * Math.max(0, 1 - fee / feeBaseline);
  const rewardTypeFit = getRewardTypeFit(answers.reward_pref, card);
  const featureFit = getFeatureFit(answers, card);
  const eligibilityMargin = Math.min(candidate.incomeMargin, candidate.creditMargin);
  const score = roundOne(value + feeFit + rewardTypeFit + featureFit + eligibilityMargin);
  const reasons = makeReasons(candidate);
  const caveats = makeCaveats(candidate, answers, hasFeeRelaxed);

  return {
    cardId: card.id,
    name: card.name,
    issuer: card.issuer,
    network: card.network,
    rank: 0,
    score,
    fees: {
      joining: card.fees.joining,
      annual: card.fees.annual,
      effectiveAnnual: candidate.effectiveFee
    },
    estimatedAnnualBenefitRs: roundInteger(candidate.benefit),
    estimatedNetAnnualValueRs: roundInteger(candidate.netValue),
    breakdown: candidate.breakdown,
    scoreParts: {
      value: roundOne(value),
      feeFit: roundOne(feeFit),
      rewardTypeFit,
      featureFit,
      eligibilityMargin
    },
    reasons,
    caveats,
    cashbackHighlights: card.cashbackHighlights,
    confidence:
      candidate.unknownCreditScore ||
      candidate.incomeMargin === 3 ||
      candidate.creditMargin === 3
        ? "low"
        : candidate.incomeMargin >= 7 && candidate.creditMargin >= 7
          ? "high"
          : "medium",
    applyUrl: `/v1/redirect/${card.id}`,
    isSample: card.isSample
  };
}

function getRewardTypeFit(preference: AnswerValue, card: Card): number {
  const pref = asScalar(preference);
  if (pref === "no_pref") return 10;
  if (pref === "cashback") {
    return card.rewards.type === "cashback" ? 15 : card.rewards.type === "points" ? 5 : 3;
  }
  if (pref === "points") {
    return card.rewards.type === "points" ? 15 : card.rewards.type === "travel" ? 8 : 5;
  }
  if (pref === "travel") {
    return card.rewards.type === "travel" ? 15 : card.features.loungeVisitsPerYear > 0 ? 8 : 0;
  }
  return 0;
}

function getFeatureFit(answers: Answers, card: Card): number {
  const upi = asScalar(answers.upi_on_card);
  const upiFit =
    upi === "yes"
      ? card.features.upiEnabled ? 7 : 0
      : upi === "maybe"
        ? card.features.upiEnabled ? 5 : 3
        : 4;
  const emi = asScalar(answers.emi);
  const emiAvailable = card.features.emiConversion.available;
  const lowApr = emiAvailable && card.features.emiConversion.interestAprPct <= 14;
  const emiFit =
    emi === "often"
      ? lowApr ? 8 : emiAvailable ? 4 : 0
      : emi === "sometimes"
        ? lowApr ? 5 : emiAvailable ? 3 : 1
        : 4;
  return upiFit + emiFit;
}

function makeReasons(candidate: ScoredCandidate): string[] {
  const sortedBreakdown = [...candidate.breakdown].sort((a, b) => b.amountRs - a.amountRs);
  const reasons = sortedBreakdown[0]?.amountRs
    ? [`Estimated rewards of about ₹${sortedBreakdown[0].amountRs.toLocaleString("en-IN")} a year on ${sortedBreakdown[0].label}.`]
    : [];
  if (candidate.effectiveFee === 0 && candidate.card.fees.annual > 0) {
    reasons.push(
      `The ₹${candidate.card.fees.annual.toLocaleString("en-IN")} annual fee is waived at this spend level.`
    );
  } else if (candidate.effectiveFee === 0) {
    reasons.push("There is no annual fee.");
  } else {
    reasons.push(`Annual fee: ₹${candidate.effectiveFee.toLocaleString("en-IN")}.`);
  }
  if (candidate.card.features.upiEnabled) reasons.push("Supports UPI payments on a RuPay credit card.");
  if (candidate.card.features.emiConversion.available) reasons.push("EMI conversion is available.");
  if (candidate.card.features.loungeVisitsPerYear > 0) {
    reasons.push(`${candidate.card.features.loungeVisitsPerYear} lounge visits per year.`);
  }
  return reasons.slice(0, 4);
}

function makeCaveats(
  candidate: ScoredCandidate,
  answers: Answers,
  hasFeeRelaxed: boolean
): string[] {
  const caveats = ["Benefits are estimates based on the selected spend pattern and sample data."];
  if (
    candidate.card.rewards.categoryRates.some((rate) => rate.monthlyCapRs !== null) ||
    candidate.card.rewards.platformRates.some((rate) => rate.monthlyCapRs !== null)
  ) {
    caveats.push("Monthly reward caps may limit bonus rewards.");
  }
  if (asScalar(answers.credit_score) === "dont_know") {
    caveats.push("Credit score is unknown, so eligibility confidence is lower.");
  }
  if (!candidate.feeEligible && hasFeeRelaxed) {
    caveats.push("This is a closest match and exceeds your stated fee comfort.");
  }
  caveats.push("Approval and credit limit are decided by the issuer.");
  return caveats.slice(0, 4);
}

function selectedOption(
  questionnaire: Questionnaire,
  questionId: string,
  value: AnswerValue | undefined
): Question["options"][number] {
  const scalar = asScalar(value);
  const question = questionnaire.questions.find((item) => item.id === questionId);
  const option = question?.options.find((item) => item.value === scalar);
  if (!option) {
    throw new Error(`Missing or invalid answer for ${questionId}.`);
  }
  return option;
}

function asScalar(value: AnswerValue | undefined): string {
  if (typeof value !== "string") {
    throw new Error("Expected a single questionnaire answer.");
  }
  return value;
}

function asArray(value: AnswerValue | undefined): string[] {
  if (!Array.isArray(value)) {
    throw new Error("Expected a multiple-choice questionnaire answer.");
  }
  return value;
}

function platformLabel(value: string): string {
  return ({ amazon: "Amazon", flipkart: "Flipkart", myntra: "Myntra", other: "Other online shopping" })[
    value
  ] ?? value;
}

function categoryLabel(value: string): string {
  return ({
    dining: "Dining",
    fuel: "Fuel",
    travel: "Travel",
    groceries: "Groceries",
    bills_utilities: "Bills and utilities",
    entertainment: "Entertainment"
  })[value] ?? value;
}

function roundOne(value: number): number {
  return roundHalfToEven(value * 10) / 10;
}

function roundInteger(value: number): number {
  return roundHalfToEven(value);
}

function roundHalfToEven(value: number): number {
  const floor = Math.floor(value);
  const fraction = value - floor;
  if (Math.abs(fraction - 0.5) < Number.EPSILON * Math.max(1, Math.abs(value))) {
    return floor % 2 === 0 ? floor : floor + 1;
  }
  return Math.round(value);
}
