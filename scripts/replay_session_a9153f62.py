"""
Replay script to verify the exact dialogue flow from session a9153f62:
Turn 1: "I want to buy a printer"
Turn 2: "Hi"
Turn 3: "Fine art peinter whixh can print 44\""
Turn 4: "Which ink does this printer use?"
Turn 5: "Can you list the speed of the printer?"
Turn 6: "can this printer print in canvas and fine art papers?"
Turn 7: "Which type of paper does this printer will print?"
Turn 8: "What will the maximum and minimum thickness it may print?"
"""

import sys
import os

sys.path.insert(0, "/opt/salesai")

from agent.orchestrator import Orchestrator
from domain.conversation_state import ConversationState

def main():
    orchestrator = Orchestrator()
    state = ConversationState(session_id="replay_a9153f62_test")

    queries = [
        "I want to buy a printer",
        "Hi",
        'Fine art peinter whixh can print 44"',
        "Which ink does this printer use?",
        "Can you list the speed of the printer?",
        "can this printer print in canvas and fine art papers?",
        "Which type of paper does this printer will print?",
        "What will the maximum and minimum thickness it may print?",
    ]

    print("\n" + "="*80)
    print("REPLAYING CUSTOMER SESSION a9153f62")
    print("="*80)

    for i, q in enumerate(queries, 1):
        print(f"\n--- Turn {i} Customer: {q}")
        res = orchestrator.process_turn(
            q,
            state=state,
        )
        reply = res.get("reply", "")
        source = res.get("source", "")
        active_p = state.active_product_id or (state.active_product.get("id") if state.active_product else None)
        print(f"Bot [source: {source}] [active_p: {active_p}]:\n{reply}\n")

if __name__ == "__main__":
    main()

