# Prerequisites

## To use the app (download from Releases)
- Windows 10/11 x64, or a 64-bit Linux desktop (Kali, Debian, Ubuntu, Fedora, Arch).
- [Ollama](https://ollama.com), running on `http://127.0.0.1:11434`, with at least one model pulled (e.g. `ollama pull qwen3:4b`).
- 8 GB RAM is enough for 4B models. A GPU helps but is not required.
- About 3 GB of disk for a 4B model plus about 100 MB for OMNI.
- Optional: [git](https://git-scm.com) 2.17 or newer, needed only for tasks that run in their own copy (isolated tasks).

Nothing else is needed: the app includes its own Python runtime and interface.

## To run from source or build the app
- [uv](https://docs.astral.sh/uv/). It installs Python 3.12 for you.
- Node.js 20 or newer (for the interface).
- Optional, only to run benchmark tasks in those languages: JDK + Maven, Rust (cargo), .NET SDK.
- Docker is only needed for the older Docker-tool generator in `core/`. The desktop app does not use it.

Setup:
```powershell
.\scripts\bootstrap.ps1   # Windows
./scripts/bootstrap.sh    # Linux
```
`scripts/doctor.ps1` / `doctor.sh` reports anything missing. The scripts never install system packages or ask for administrator rights.
