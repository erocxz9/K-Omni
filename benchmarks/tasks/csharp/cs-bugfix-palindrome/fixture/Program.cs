static void Check(bool ok, string name)
{
    if (!ok) { System.Console.Error.WriteLine("FAIL " + name); System.Environment.Exit(1); }
}

Check(Text.IsPalindrome("level"), "simple");
Check(Text.IsPalindrome("A man, a plan, a canal: Panama"), "mixed");
Check(!Text.IsPalindrome("omni"), "negative");
System.Console.WriteLine("OK");
