import { describe, expect, it } from "vitest";
import { buildApp } from "../src/app.js";

describe("API scaffold", () => {
  it("reports health", async () => {
    const app = await buildApp({ logger: false });
    const response = await app.inject({ method: "GET", url: "/health" });

    expect(response.statusCode).toBe(200);
    expect(response.json()).toEqual({ status: "ok" });
    await app.close();
  });
});
