"""대화 한 턴을 푸는 바깥 그래프(멀티턴). 해석은 커널 `core.dialogue`, 답은 안쪽 그래프(`agent.service.answer_run`)가 한다."""

from .service import DialogueResult, dialogue_context, respond
from .state import DialogueContext

__all__ = ["DialogueContext", "DialogueResult", "dialogue_context", "respond"]
