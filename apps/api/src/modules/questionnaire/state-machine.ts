import type { Question, Questionnaire } from "@cardwise/shared";

export type AnswerValue = string | string[];
export type Answers = Record<string, AnswerValue>;

export interface QuestionnaireState {
  answers: Answers;
  currentQuestionId: string | null;
  status: "in_progress" | "complete";
}

export type SubmitErrorCode =
  | "UNKNOWN_QUESTION"
  | "QUESTION_NOT_CURRENT"
  | "INVALID_VALUE"
  | "EMPTY_SELECTION"
  | "TOO_MANY_SELECTIONS";

export type SubmitResult =
  | { ok: true; state: QuestionnaireState }
  | { ok: false; code: SubmitErrorCode; message: string };

export function startQuestionnaire(questionnaire: Questionnaire): QuestionnaireState {
  return advance(questionnaire, { answers: {}, currentQuestionId: null, status: "in_progress" });
}

export function advance(
  questionnaire: Questionnaire,
  state: QuestionnaireState
): QuestionnaireState {
  const question = questionnaire.questions.find(
    (candidate) =>
      state.answers[candidate.id] === undefined && shouldAsk(candidate, state.answers)
  );
  return {
    ...state,
    currentQuestionId: question?.id ?? null,
    status: question ? "in_progress" : "complete"
  };
}

export function getQuestion(
  questionnaire: Questionnaire,
  questionId: string | null
): Question | null {
  return questionnaire.questions.find((question) => question.id === questionId) ?? null;
}

export function submitAnswer(
  questionnaire: Questionnaire,
  state: QuestionnaireState,
  questionId: string,
  value: AnswerValue
): SubmitResult {
  const question = getQuestion(questionnaire, questionId);
  if (!question) {
    return { ok: false, code: "UNKNOWN_QUESTION", message: "That question does not exist." };
  }
  if (state.currentQuestionId !== questionId && state.answers[questionId] === undefined) {
    return {
      ok: false,
      code: "QUESTION_NOT_CURRENT",
      message: "Answer the current question before continuing."
    };
  }
  const validation = validateValue(question, value);
  if (validation) {
    return validation;
  }

  const answers: Answers = { ...state.answers, [questionId]: value };
  for (const candidate of questionnaire.questions) {
    if (answers[candidate.id] !== undefined && !shouldAsk(candidate, answers)) {
      delete answers[candidate.id];
    }
  }
  return { ok: true, state: advance(questionnaire, { ...state, answers }) };
}

export function goBack(
  questionnaire: Questionnaire,
  state: QuestionnaireState
): QuestionnaireState {
  const answered = questionnaire.questions.filter(
    (question) => state.answers[question.id] !== undefined && shouldAsk(question, state.answers)
  );
  const previous = answered[answered.length - 1];
  if (!previous) {
    return state;
  }
  const answers = { ...state.answers };
  delete answers[previous.id];
  return advance(questionnaire, { ...state, answers });
}

export function questionProgress(
  questionnaire: Questionnaire,
  state: QuestionnaireState
): { current: number; total: number } {
  const active = questionnaire.questions.filter((question) => shouldAsk(question, state.answers));
  const currentIndex = active.findIndex((question) => question.id === state.currentQuestionId);
  const total = state.answers.online_shopper === "no"
    ? questionnaire.questions.length - 1
    : questionnaire.questions.length;
  return {
    current: state.status === "complete" ? active.length : Math.max(1, currentIndex + 1),
    total
  };
}

function shouldAsk(question: Question, answers: Answers): boolean {
  if (!question.askIf) {
    return true;
  }
  const answer = answers[question.askIf.questionId];
  return answer === question.askIf.equals;
}

function validateValue(question: Question, value: AnswerValue): SubmitResult | null {
  if (question.type === "multi") {
    if (!Array.isArray(value) || value.length === 0) {
      return {
        ok: false,
        code: "EMPTY_SELECTION",
        message: "Choose at least one option."
      };
    }
    if (question.maxSelect !== undefined && value.length > question.maxSelect) {
      return {
        ok: false,
        code: "TOO_MANY_SELECTIONS",
        message: `Choose no more than ${question.maxSelect} options.`
      };
    }
    if (new Set(value).size !== value.length || !value.every((item) => optionExists(question, item))) {
      return { ok: false, code: "INVALID_VALUE", message: "Choose valid options." };
    }
    return null;
  }
  if (Array.isArray(value) || !optionExists(question, value)) {
    return { ok: false, code: "INVALID_VALUE", message: "Choose a valid option." };
  }
  return null;
}

function optionExists(question: Question, value: string): boolean {
  return question.options.some((option) => option.value === value);
}
