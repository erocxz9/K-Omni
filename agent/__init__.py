"""OMNI agent core: a local-model tool-calling loop (standard library only)."""
import os

# Windows looks for programs in the current folder first; started inside a project, OMNI would run its git.exe
os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
