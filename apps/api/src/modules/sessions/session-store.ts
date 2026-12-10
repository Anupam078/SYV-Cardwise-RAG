import type { QuestionnaireState } from "../questionnaire/state-machine.js";
import { randomUUID } from "node:crypto";

export interface Session {
  id: string;
  state: QuestionnaireState;
  createdAt: number;
  updatedAt: number;
}

export interface SessionStore {
  create(state: QuestionnaireState): Session;
  get(id: string): Session | undefined;
  save(session: Session): void;
}

export class MemorySessionStore implements SessionStore {
  private readonly sessions = new Map<string, Session>();

  constructor(
    private readonly ttlMs = 2 * 60 * 60 * 1000,
    private readonly maxEntries = 1000,
    private readonly now: () => number = Date.now
  ) {}

  create(state: QuestionnaireState): Session {
    this.removeExpired();
    while (this.sessions.size >= this.maxEntries) {
      const oldest = this.sessions.keys().next().value;
      if (oldest === undefined) break;
      this.sessions.delete(oldest);
    }
    const time = this.now();
    const session = { id: randomUUID(), state, createdAt: time, updatedAt: time };
    this.sessions.set(session.id, session);
    return session;
  }

  get(id: string): Session | undefined {
    const session = this.sessions.get(id);
    if (!session) return undefined;
    if (this.now() - session.updatedAt >= this.ttlMs) {
      this.sessions.delete(id);
      return undefined;
    }
    return session;
  }

  save(session: Session): void {
    if (!this.sessions.has(session.id)) {
      throw new Error("Cannot save a session that is not in the store.");
    }
    const updated = { ...session, updatedAt: this.now() };
    this.sessions.delete(session.id);
    this.sessions.set(updated.id, updated);
  }

  private removeExpired(): void {
    for (const [id, session] of this.sessions) {
      if (this.now() - session.updatedAt >= this.ttlMs) {
        this.sessions.delete(id);
      }
    }
  }
}
