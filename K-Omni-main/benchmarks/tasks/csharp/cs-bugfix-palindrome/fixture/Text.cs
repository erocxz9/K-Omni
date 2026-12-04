public static class Text
{
    public static bool IsPalindrome(string s)
    {
        var chars = s.ToCharArray();
        System.Array.Reverse(chars);
        return new string(chars) == s;
    }
}
