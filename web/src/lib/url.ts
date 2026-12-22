/** Query strings: pages keep their state in the URL (filters, explorer line, chart segment). */

type Params = Record<string, string | string[] | undefined>;

/** A page's searchParams as URLSearchParams (repeated keys: the first value). */
export function searchString(params: Params): URLSearchParams {
  return new URLSearchParams(
    Object.entries(params).flatMap(([k, v]) => {
      const value = Array.isArray(v) ? v[0] : v;
      return value === undefined ? [] : [[k, value]];
    }),
  );
}

/**
 * The current URL with some parameters changed (`null` removes one); the filters and
 * anything else stay. Defaults are left out so URLs stay short.
 */
export function withParams(current: string | URLSearchParams, changes: Record<string, string | null>): string {
  const query = new URLSearchParams(current);
  for (const [key, value] of Object.entries(changes)) {
    if (value === null || value === "") query.delete(key);
    else query.set(key, value);
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}

