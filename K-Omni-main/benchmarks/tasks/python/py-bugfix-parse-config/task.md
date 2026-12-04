parse_line() in config.py breaks when a value itself contains '='. Fix it so only the first '=' separates key and value. Keep the existing behaviour otherwise; the tests in tests/ must pass.
