"""The Squad tab's Behavior page after the Gambits-only work (2026-12-08): Role, Mode and the job rules editor are gone
from the launcher, because the server no longer reads what they wrote. No game, no database, no window is opened: the
launcher's source is read and parsed.

    python -m unittest test_behavior_page
"""
import ast
import os
import sys
import unittest

KIT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, KIT)
import launcher_squad as sq    # noqa: E402

GUI = os.path.join(KIT, "launcher_gui.pyw")


def source():
    with open(GUI, encoding="utf-8") as handle:
        return handle.read()


class BehaviorPage(unittest.TestCase):
    def test_the_page_says_where_behaviour_is_set(self):
        text = sq.BEHAVIOR_TEXT
        for word in ("/gambits", "Stock set", "Party roles", "Squads menu"):
            self.assertIn(word, text)
        self.assertNotIn("%", text)   # (shown as plain text; nothing to format)

    def test_the_old_help_is_gone(self):
        self.assertFalse(hasattr(sq, "behavior_help_text"))
        self.assertFalse(hasattr(sq, "ROLE_FOOTER"))
        # stored values and older tools can still be read
        self.assertEqual(sq.decode_behavior(sq.encode_behavior("tank", "conserve")), ("tank", "conserve"))

    def test_the_window_has_no_role_mode_or_rules_editor(self):
        text = source()
        tree = ast.parse(text)
        classes = {node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}
        self.assertNotIn("RulesEditor", classes)
        self.assertNotIn("RuleDialog", classes)
        functions = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        self.assertNotIn("apply_behavior", functions)
        self.assertNotIn("open_rules", functions)
        self.assertIn("build_behavior_page", functions)
        self.assertIn("show_behavior", functions)
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        self.assertNotIn("lr", names)             # launcher_rules is no longer used by the window
        attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        for gone in ("role_box", "mode_box", "set_behavior", "get_behavior", "behavior_help_text", "ROLE_FOOTER"):
            self.assertNotIn(gone, attributes)
        self.assertIn("BEHAVIOR_TEXT", attributes)

    def test_greetings_still_have_their_lua_writer(self):
        # launcher_rules.py stays: the Greetings page writes its Lua with it (launcher_squad.write_greetings_lua)
        self.assertTrue(os.path.isfile(os.path.join(KIT, "launcher_rules.py")))
        import launcher_rules as lr
        self.assertTrue(callable(lr.lua_value))


if __name__ == "__main__":
    unittest.main()
