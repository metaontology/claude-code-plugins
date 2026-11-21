"""시험이 scripts/ 의 모듈을 import 하게 경로를 넣는다."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
