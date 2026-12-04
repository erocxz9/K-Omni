const test = require("node:test");
const assert = require("node:assert");
const { sumPositive } = require("../src/sum");

test("mixed", () => assert.strictEqual(sumPositive([1, -2, 3]), 4));
test("all negative", () => assert.strictEqual(sumPositive([-1, -5]), 0));
test("zero ignored", () => assert.strictEqual(sumPositive([0, 2]), 2));
