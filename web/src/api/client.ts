/** The server says there is no valid login. The page shows how to get one. */
export class AuthError extends Error {
  constructor() {
    super("Not logged in");
    this.name = "AuthError";
  }
}

/** Any other non-success answer. */
export class ApiError extends Error {
  readonly status: number;
  constructor(status: number) {
    super(`The server answered ${status}`);
    this.name = "ApiError";
    this.status = status;
  }
}

/** GET a JSON endpoint with the login cookie. */
export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
    signal,
  });
  if (response.status === 401) throw new AuthError();
  if (!response.ok) throw new ApiError(response.status);
  return (await response.json()) as T;
}

/** PUT a JSON body and read the JSON answer. A 422 means the server refused the
 *  values; it reaches the caller as an ApiError like any other failure. */
export async function putJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, {
    method: "PUT",
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (response.status === 401) throw new AuthError();
  if (!response.ok) throw new ApiError(response.status);
  return (await response.json()) as T;
}
