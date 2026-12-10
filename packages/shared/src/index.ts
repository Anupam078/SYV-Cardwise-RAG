import { z } from "zod";

export const CardSchema = z.object({
  id: z.string().min(1),
  name: z.string().min(1),
  issuer: z.string().min(1),
  network: z.string().min(1),
  tier: z.string().min(1),
  fees: z.object({
    joining: z.number().nonnegative(),
    annual: z.number().nonnegative(),
    annualWaiverSpend: z.number().nonnegative().nullable()
  }),
  eligibility: z.object({
    minMonthlyIncome: z.number().nonnegative(),
    minCreditScore: z.number().nonnegative()
  }),
  rewards: z.object({
    type: z.enum(["cashback", "points", "travel"]),
    baseRatePct: z.number().nonnegative(),
    categoryRates: z.array(
      z.object({
        category: z.string(),
        ratePct: z.number().nonnegative(),
        monthlyCapRs: z.number().nonnegative().nullable()
      })
    ),
    platformRates: z.array(
      z.object({
        platform: z.string(),
        ratePct: z.number().nonnegative(),
        monthlyCapRs: z.number().nonnegative().nullable()
      })
    ),
    upiRatePct: z.number().nonnegative().nullable()
  }),
  features: z.object({
    upiEnabled: z.boolean(),
    emiConversion: z.object({
      available: z.boolean(),
      processingFeePct: z.number().nonnegative(),
      interestAprPct: z.number().nonnegative()
    }),
    loungeVisitsPerYear: z.number().nonnegative(),
    fuelSurchargeWaiver: z.boolean()
  }),
  benefits: z.array(z.string()),
  cashbackHighlights: z.array(z.string()),
  applyUrl: z.string().url(),
  isSample: z.boolean(),
  lastVerified: z.iso.date()
});

export const QuestionOptionSchema = z.object({
  value: z.string(),
  label: z.string(),
  min: z.number().nullable().optional(),
  max: z.number().nullable().optional(),
  midpoint: z.number().optional(),
  maxFee: z.number().nullable().optional()
});

export const QuestionSchema = z.object({
  id: z.string().min(1),
  text: z.string().min(1),
  type: z.enum(["single", "multi", "boolean"]),
  required: z.boolean(),
  options: z.array(QuestionOptionSchema).min(1),
  askIf: z.object({ questionId: z.string(), equals: z.string() }).optional(),
  maxSelect: z.number().int().positive().optional()
});

export const CardCatalogueSchema = z.object({
  version: z.number().int().positive(),
  cards: z.array(CardSchema).min(1)
});

export const QuestionnaireSchema = z.object({
  version: z.number().int().positive(),
  questions: z.array(QuestionSchema).min(1)
});

export const ApiErrorSchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    requestId: z.string()
  })
});

export const RecommendationSchema = z.object({
  cardId: z.string(),
  name: z.string(),
  issuer: z.string(),
  network: z.string(),
  rank: z.number().int().positive(),
  score: z.number(),
  fees: z.object({
    joining: z.number(),
    annual: z.number(),
    effectiveAnnual: z.number()
  }),
  estimatedAnnualBenefitRs: z.number(),
  estimatedNetAnnualValueRs: z.number(),
  breakdown: z.array(z.object({ label: z.string(), amountRs: z.number() })),
  scoreParts: z.object({
    value: z.number(),
    feeFit: z.number(),
    rewardTypeFit: z.number(),
    featureFit: z.number(),
    eligibilityMargin: z.number()
  }),
  reasons: z.array(z.string()),
  caveats: z.array(z.string()),
  cashbackHighlights: z.array(z.string()),
  confidence: z.enum(["high", "medium", "low"]),
  applyUrl: z.string(),
  isSample: z.boolean()
});

export const RecommendationResultSchema = z.object({
  engineVersion: z.string(),
  closestMatches: z.boolean(),
  disclaimer: z.string(),
  results: z.array(RecommendationSchema)
});

export type Card = z.infer<typeof CardSchema>;
export type QuestionOption = z.infer<typeof QuestionOptionSchema>;
export type Question = z.infer<typeof QuestionSchema>;
export type CardCatalogue = z.infer<typeof CardCatalogueSchema>;
export type Questionnaire = z.infer<typeof QuestionnaireSchema>;
export type Recommendation = z.infer<typeof RecommendationSchema>;
export type RecommendationResult = z.infer<typeof RecommendationResultSchema>;
