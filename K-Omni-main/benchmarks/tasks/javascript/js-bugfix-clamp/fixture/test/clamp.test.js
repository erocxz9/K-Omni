const test = require("node:test");
const assert = require("node:assert");
const { clamp } = require("../src/clamp");

test("inside range", () => assert.strictEqual(clamp(5, 0, 10), 5));
test("below range", () => assert.strictEqual(clamp(-3, 0, 10), 0));
test("above range", () => assert.strictEqual(clamp(42, 0, 10), 10));
