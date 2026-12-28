"""테스트 전체에 필요한 환경을 준비한다."""

import os

# 설정은 import 시점에 읽으므로 그 전에 테스트용 키를 넣는다.
os.environ["HMAC_SECRET_KEY"] = "ab" * 32
