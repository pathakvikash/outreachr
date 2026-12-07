import test from "node:test";
import assert from "node:assert/strict";
import { connState } from "../lib/conn.ts";

test("connection states", () => {
  assert.equal(connState(null, null), "unreachable");
  assert.equal(connState({ auth_required: false }, null), "ok");
  assert.equal(connState({ auth_required: true }, 200), "ok");
  assert.equal(connState({ auth_required: true }, 401), "unauthorized");
  assert.equal(connState({ auth_required: true }, null), "unreachable");
});
