"""Chat with the agent from the terminal:  python -m app.agents.main"""

import os
from pprint import pprint

# Terminal chat runs without the database: use the built-in demo data.
for _flag in ("AGENT_USE_MOCK_RAG", "AGENT_USE_MOCK_SCHEDULING", "AGENT_USE_MOCK_BACKEND"):
    os.environ.setdefault(_flag, "true")

from app.agents.agent.agent_loop import run_agent
from app.agents.config.settings import AGENT_NAME
from app.agents.memory.memory_store import initialize_database


def main():

    initialize_database()

    user_id = input("User ID [CAND001]: ").strip() or "CAND001"

    user_role = input("Role (candidate / employee / hr_recruiter) [candidate]: ").strip() or "candidate"

    print("=" * 50)
    print(AGENT_NAME)
    print(f"Current User: {user_id} ({user_role})")
    print("Type 'exit' to stop")
    print("=" * 50)

    while True:

        user_input = input("\nYou: ").strip()

        if user_input.lower() == "exit":

            print("Goodbye!")

            break

        if not user_input:

            continue

        response = run_agent(
            user_input,
            user_id,
            user_role=user_role
        )

        print("\nAgent Response:")

        pprint(response["result"] if response["status"] == "success" else response)


if __name__ == "__main__":
    main()
