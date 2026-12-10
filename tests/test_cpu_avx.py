"""The first-run wizard's model-size advice accounts for CPUs without AVX2 (packaged-build issue seen on Kali)."""
import sys

import pytest

from agent.api import recommend_model_size
from agent.gpu import detect_avx2

GB = 1024 ** 3


@pytest.mark.skipif(sys.platform == "win32", reason="Linux reads /proc/cpuinfo")
def test_avx2_read_from_cpu_flags(tmp_path):
    with_avx2, without = tmp_path / "a", tmp_path / "b"
    with_avx2.write_text("processor\t: 0\nflags\t\t: fpu sse2 avx avx2 fma\n", encoding="utf-8")
    without.write_text("processor\t: 0\nflags\t\t: fpu sse2 sse4_2\n", encoding="utf-8")
    assert detect_avx2(str(with_avx2)) is True
    assert detect_avx2(str(without)) is False
    assert detect_avx2(str(tmp_path / "missing")) is None


def test_detect_avx2_on_this_machine_gives_a_clear_answer_or_none():
    assert detect_avx2() in (True, False, None)


def test_advice_warns_about_a_cpu_without_avx2():
    ram = {"total_bytes": 8 * GB}
    assert "AVX2" not in recommend_model_size(ram, None)                    # unknown: no claim
    assert "AVX2" not in recommend_model_size(ram, None, avx2=True)
    slow = recommend_model_size(ram, None, avx2=False)
    assert "no AVX2" in slow and "1-3B" in slow
    assert "AVX2" not in recommend_model_size(ram, {"total_bytes": 4 * GB}, avx2=False)   # the GPU does the work
