import test from "node:test";
import assert from "node:assert/strict";
import { splitNdjson } from "../lib/ndjson.ts";

test("line split across two chunks", () => {
  const a = splitNdjson("", '{"type":"step","la');
  assert.deepEqual(a.lines, []);
  const b = splitNdjson(a.rest, 'bel":"x"}\n{"type":"result"}\n');
  assert.deepEqual(b.lines, ['{"type":"step","label":"x"}', '{"type":"result"}']);
  assert.equal(b.rest, "");
});

test("trailing line without newline is emitted on final", () => {
  const a = splitNdjson("", '{"a":1}\n{"b":2}');
  assert.deepEqual(a.lines, ['{"a":1}']);
  const end = splitNdjson(a.rest, "", true);
  assert.deepEqual(end.lines, ['{"b":2}']);
});

test("empty lines are skipped", () => {
  const a = splitNdjson("", '\n{"a":1}\n\n  \n{"b":2}\n');
  assert.deepEqual(a.lines, ['{"a":1}', '{"b":2}']);
});
