import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import {
  CardCatalogueSchema,
  QuestionnaireSchema
} from "@cardwise/shared";

const dataDirectory = resolve(import.meta.dirname, "../../../data");

export const cards = CardCatalogueSchema.parse(
  JSON.parse(readFileSync(resolve(dataDirectory, "cards.seed.json"), "utf8"))
).cards;
export const questionnaire = QuestionnaireSchema.parse(
  JSON.parse(readFileSync(resolve(dataDirectory, "questionnaire.json"), "utf8"))
);
