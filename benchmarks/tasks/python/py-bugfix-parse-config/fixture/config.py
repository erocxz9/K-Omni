def parse_line(line):
    """Parse 'key = value' into a (key, value) tuple with surrounding spaces removed."""
    key, value = line.split("=")
    return key.strip(), value.strip()
