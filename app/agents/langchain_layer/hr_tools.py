"""The agent's tools as LangChain tools, so an LLM can call them. Every call still goes
through the Tool Gateway, so the same validation and permissions apply."""

from langchain_core.tools import tool

from app.agents.tools.tool_gateway import execute_tool


def build_hr_tools(user_id, user_role="candidate"):

    @tool
    def get_available_slots() -> dict:
        """List the interview slots that are still free."""

        return execute_tool(
            "get_available_slots",
            {},
            user_id,
            user_role
        )


    @tool
    def retrieve_job(job_id: str) -> dict:
        """Get a job's title, description, required skills and experience."""

        return execute_tool(
            "retrieve_job",
            {"job_id": job_id},
            user_id,
            user_role
        )


    @tool
    def retrieve_policy(question: str) -> dict:
        """Answer an HR policy question from the approved company documents, with sources."""

        return execute_tool(
            "retrieve_policy",
            {"question": question},
            user_id,
            user_role
        )


    return [
        get_available_slots,
        retrieve_job,
        retrieve_policy
    ]
