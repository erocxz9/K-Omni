const test = require("node:test");
const assert = require("node:assert");
const { titleCase } = require("../src/text");

test("every word", () => assert.strictEqual(titleCase("hello big world"), "Hello Big World"));
test("mixed case", () => assert.strictEqual(titleCase("hELLO wORLD"), "Hello World"));
test("single", () => assert.strictEqual(titleCase("omni"), "Omni"));
