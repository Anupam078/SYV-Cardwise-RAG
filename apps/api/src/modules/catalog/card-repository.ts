import type { Card } from "@cardwise/shared";

export interface CardRepository {
  findAll(): Card[];
  findById(id: string): Card | undefined;
}

export class JsonCardRepository implements CardRepository {
  constructor(private readonly cards: Card[]) {}

  findAll(): Card[] {
    return this.cards;
  }

  findById(id: string): Card | undefined {
    return this.cards.find((card) => card.id === id);
  }
}
