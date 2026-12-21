import { type APIRequestContext, expect } from "@playwright/test";

import { API_URL } from "../playwright.config";

/** Reads the API directly, so a test can check that the page shows exactly what the API returned. */
export async function apiData<T>(request: APIRequestContext, path: string): Promise<T> {
  const response = await request.get(`${API_URL}/api/v1${path}`);
  expect(response.ok(), `${path} answered ${response.status()}`).toBeTruthy();
  return (await response.json()).data as T;
}

export const HELD = ["Linette Jun", "Alexandra Tomita"];
