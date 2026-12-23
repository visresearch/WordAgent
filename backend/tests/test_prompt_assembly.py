import unittest
from pathlib import Path

from app.services.agent import prompts as single_prompts
from app.services.agent.subagents import (
    SUB_AGENT_PROMPT_FILES,
    SUB_AGENT_TOOLS,
    SUB_AGENTS,
    build_sub_agent_system_prompt,
    resolve_sub_agent_tools,
)
from app.services.agent.tools import AGENT_BASE_TOOLS, TOOL_MAP, resolve_mcp_tool_names


class PromptAssemblyTests(unittest.TestCase):
    def test_document_addressing_is_shared_by_agent_and_ask(self) -> None:
        for mode in ("agent", "ask"):
            prompt = single_prompts.get_agent_prompt(mode)
            self.assertEqual(prompt.count("## Document Addressing"), 1)
            self.assertIn("startParaIndex=0, endParaIndex=-1", prompt)
            self.assertIn("startParaIndex=0, endParaIndex=0", prompt)
            self.assertNotIn("Avoid full-document one-shot reads", prompt)

    def test_single_agent_and_ask_mode_are_isolated(self) -> None:
        agent_prompt = single_prompts.get_agent_prompt("agent")
        ask_prompt = single_prompts.get_agent_prompt("ask")

        agent_only_sections = (
            "Default Document Style",
            "generate_document Usage Policy",
            "delete_document Usage Policy",
            "insert_break Usage Policy",
            "Built-in Document Reviewer",
        )
        for section in agent_only_sections:
            self.assertIn(section, agent_prompt)
            self.assertNotIn(section, ask_prompt)

        self.assertNotIn("Use `generate_document` for document content", ask_prompt)
        self.assertNotIn("run_sub_agent Usage Policy", agent_prompt)

    def test_single_agent_has_bounded_document_review(self) -> None:
        agent_prompt = single_prompts.get_agent_prompt("agent")

        self.assertIn("Bounded, evidence-driven review", agent_prompt)
        self.assertIn('read_document(mode="full")', agent_prompt)
        self.assertIn("pageStart", agent_prompt)
        self.assertIn("pageEnd", agent_prompt)
        self.assertIn("one review pass and one correction pass", agent_prompt)
        self.assertIn("no routine rereading after successful writes", agent_prompt)
        self.assertIn("Failed, partial, or unknown writes require targeted state recovery", agent_prompt)
        self.assertIn("not paragraph styles (`pStyle`)", agent_prompt)
        self.assertNotIn("Mandatory final reviewer pass", agent_prompt)
        self.assertNotIn("Re-read each corrected range", agent_prompt)
        self.assertNotIn("perform the required reviewer pass first", agent_prompt)

    def test_single_agent_does_not_register_sub_agent_tool(self) -> None:
        self.assertNotIn("run_sub_agent", {tool.name for tool in AGENT_BASE_TOOLS})

    def test_prompts_do_not_restore_conflicting_retry_or_read_rules(self) -> None:
        assembled = single_prompts.get_agent_prompt("agent")
        self.assertNotIn("Tool fails | Retry once", assembled)
        self.assertNotIn("Call `read_document` first", assembled)
        self.assertNotIn("Call read_document first", assembled)

    def test_all_sub_agents_are_read_only(self) -> None:
        allowed = {"list_document", "read_document", "search_document"}
        for tools in SUB_AGENT_TOOLS.values():
            self.assertLessEqual(set(tools), allowed)
        for sub_agent in SUB_AGENTS.values():
            self.assertLessEqual(set(sub_agent.get_allowed_tools()), allowed)
            tools, by_name = resolve_sub_agent_tools(sub_agent.agent_type)
            self.assertEqual([tool.name for tool in tools], sub_agent.get_allowed_tools())
            self.assertEqual(set(by_name), allowed)

    def test_mcp_name_conflicts_are_resolved_without_mutating_shared_tools(self):
        builtin = TOOL_MAP["read_document"]
        remote = builtin.model_copy()
        other = builtin.model_copy(update={"name": "mcp_read_document"})
        resolved = resolve_mcp_tool_names([builtin], [other, remote, remote])
        self.assertEqual(
            [tool.name for tool in resolved],
            ["mcp_read_document", "mcp_mcp_read_document", "mcp_mcp_mcp_read_document"],
        )
        self.assertIs(resolved[0], other)
        self.assertEqual(remote.name, "read_document")

    def test_sub_agent_prompts_load_from_sub_agent_directory(self) -> None:
        backend_dir = Path(__file__).resolve().parents[1]
        new_dir = backend_dir / "app/services/agent/subagents/prompts"
        old_dir = backend_dir / "app/services/agent/prompts"

        for agent_type, prompt_files in SUB_AGENT_PROMPT_FILES.items():
            prompt = build_sub_agent_system_prompt(agent_type)
            self.assertTrue(prompt)
            for prompt_file in prompt_files:
                self.assertTrue((new_dir / prompt_file).is_file())
                self.assertFalse((old_dir / prompt_file).exists())

    def test_default_document_style_has_one_shared_source(self) -> None:
        backend_dir = Path(__file__).resolve().parents[1]
        shared = backend_dir / "app/services/tools/prompts/system-prompt-default-document-style.md"
        old_single = backend_dir / "app/services/agent/prompts/system-prompt-default-recommend-document-style.md"

        self.assertTrue(shared.is_file())
        self.assertFalse(old_single.exists())


if __name__ == "__main__":
    unittest.main()


def test_deletion_policy_uses_only_inclusive_ranges_and_explicit_table_boundaries():
    prompt = single_prompts.get_agent_prompt("agent")
    assert "delete_document(startParaID, endParaID)" in prompt
    assert "Table deletion is supported only through `delete_document`" in prompt
    assert "Split non-contiguous targets into separate range calls" in prompt
    assert "`paraIDs` lists" in prompt
    assert "lists every independent target ID" not in prompt
