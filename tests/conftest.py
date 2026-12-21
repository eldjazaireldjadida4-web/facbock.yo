from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# حالة جلسة مفاتيح Gemini الميتة (4.49.51) لا تتسرب بين الاختبارات:
# مفتاح وهمي واحد يُعلَّم ميتاً في اختبار فيُتخطى في التالي.
@pytest.fixture(autouse=True)
def _clear_dead_gemini_keys():
    import ai_client

    ai_client.clear_dead_keys()
    yield
    ai_client.clear_dead_keys()
