const test = require("node:test");
const assert = require("node:assert");
const { chunk, last } = require("../src/arrays");

test("even split", () => assert.deepStrictEqual(chunk([1, 2, 3, 4], 2), [[1, 2], [3, 4]]));
test("remainder", () => assert.deepStrictEqual(chunk([1, 2, 3], 2), [[1, 2], [3]]));
test("empty", () => assert.deepStrictEqual(chunk([], 3), []));
test("bad size", () => assert.throws(() => chunk([1], 0), RangeError));
test("last kept", () => assert.strictEqual(last([1, 2]), 2));
