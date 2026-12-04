import test from "node:test";
import assert from "node:assert";
import { countWords } from "../src/words.mjs";

test("simple", () => assert.strictEqual(countWords("one two three"), 3));
test("extra spaces", () => assert.strictEqual(countWords("  one   two  "), 2));
test("empty", () => assert.strictEqual(countWords("   "), 0));
