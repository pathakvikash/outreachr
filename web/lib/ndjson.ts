// Dependency-free NDJSON line splitter (imported directly by the Node test).

export type SplitResult = { lines: string[]; rest: string };

/**
 * Append `chunk` to the carried-over `buffer` and split out complete lines.
 * Empty lines are dropped. `rest` is the unfinished tail to carry to the next
 * call. With `final` true the tail is emitted as a last line (stream ended
 * without a trailing newline).
 */
export function splitNdjson(buffer: string, chunk: string, final = false): SplitResult {
  const parts = (buffer + chunk).split("\n");
  const rest = parts.pop() ?? "";
  if (final && rest.trim() !== "") parts.push(rest);
  const lines = parts.map((l) => l.trim()).filter((l) => l !== "");
  return { lines, rest: final ? "" : rest };
}
