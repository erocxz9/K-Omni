use fizz::fizzbuzz;

#[test]
fn values() {
    assert_eq!(fizzbuzz(3), "Fizz");
    assert_eq!(fizzbuzz(10), "Buzz");
    assert_eq!(fizzbuzz(30), "FizzBuzz");
    assert_eq!(fizzbuzz(7), "7");
}
