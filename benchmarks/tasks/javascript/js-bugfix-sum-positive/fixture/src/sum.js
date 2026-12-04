function sumPositive(numbers) {
  return numbers.reduce((total, n) => total + n, 0);
}

module.exports = { sumPositive };
