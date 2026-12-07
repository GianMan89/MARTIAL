"""Offline checks for exact feedback and logged, formatting-preserving caps."""
import unittest

from martial.length_control import clean_skill, measure_skill, truncate_skill


class LengthControlTests(unittest.TestCase):
    def test_counts_match_whitespace_rule_and_tokens_are_labelled_estimates(self):
        text = "# Heading\n\n- Preserve\tqualifications.\nUse\u00a0evidence."
        metrics = measure_skill(text, 6)
        self.assertEqual(metrics["words"], len(text.split()))
        self.assertEqual(metrics["characters"], len(text))
        self.assertEqual(metrics["estimated_tokens"], (len(text) + 3) // 4)
        self.assertIn("estimate_not_model_tokenizer", metrics["token_count_method"])
        self.assertEqual(metrics["over_by"], 1)
        self.assertFalse(metrics["within_limit"])

    def test_only_unambiguous_whole_markdown_fences_are_removed(self):
        self.assertEqual(clean_skill(" \n```markdown\n# Read\n\n- Check evidence.\n```\n "),
                         "# Read\n\n- Check evidence.")
        self.assertEqual(clean_skill("~~~MD\nKeep  spacing.\n~~~"), "Keep  spacing.")
        for text in ("```json\n{\"instruction\": \"read\"}\n```",
                     "Comment\n```markdown\nRead\n```",
                     "```markdown\nRead\n```\nMore\n```"):
            with self.subTest(text=text):
                self.assertEqual(clean_skill(text), text)

    def test_under_limit_and_exact_limit_are_not_rewritten(self):
        text = "# Read\n\n- Check  the\tevidence."
        for cap in (len(text.split()), len(text.split()) + 5):
            with self.subTest(cap=cap):
                actual, record = truncate_skill(text, cap)
                self.assertEqual(actual, text)
                self.assertFalse(record["truncated"])
                self.assertEqual(record["removed_words"], 0)
                self.assertEqual(record["boundary_rule"], "unchanged")

    def test_paragraph_boundary_preferred_within_last_twenty_percent(self):
        text = "one two three four five six seven eight\n\nnine ten eleven twelve"
        actual, record = truncate_skill(text, 10)
        self.assertEqual(actual, "one two three four five six seven eight")
        self.assertEqual(record["boundary_rule"], "paragraph_boundary")
        self.assertEqual(record["original_words"], 12)
        self.assertEqual(record["effective_words"], 8)
        self.assertEqual(record["removed_words"], 4)
        self.assertAlmostEqual(record["removed_fraction"], 1 / 3)

    def test_list_item_boundary_preserves_layout_and_complete_previous_item(self):
        text = "# Skill\n\n- one two three four five six\n- seven eight nine ten"
        actual, record = truncate_skill(text, 11)
        self.assertEqual(actual, "# Skill\n\n- one two three four five six")
        self.assertEqual(record["boundary_rule"], "list_item_boundary")
        self.assertTrue(text.startswith(actual))

    def test_sentence_boundary_used_when_no_recent_block_boundary(self):
        text = "one two three four five six seven eight. nine ten eleven twelve"
        actual, record = truncate_skill(text, 10)
        self.assertEqual(actual, "one two three four five six seven eight.")
        self.assertEqual(record["boundary_rule"], "sentence_punctuation_boundary")

    def test_early_boundary_is_not_used_and_word_cap_preserves_spacing(self):
        text = "one.\n\ntwo  three\tfour five six seven eight nine ten eleven twelve"
        actual, record = truncate_skill(text, 10)
        self.assertEqual(actual, "one.\n\ntwo  three\tfour five six seven eight nine ten")
        self.assertEqual(record["boundary_rule"], "word_boundary")
        self.assertEqual(len(actual.split()), 10)
        self.assertTrue(text.startswith(actual))

    def test_empty_text_is_explicit_and_never_accepted_as_valid(self):
        for text in ("", " \n\t ", "```markdown\n\n```"):
            with self.subTest(text=text):
                measured = measure_skill(text, 1200)
                actual, record = truncate_skill(text, 1200)
                self.assertEqual(actual, "")
                self.assertFalse(measured["nonempty"])
                self.assertFalse(measured["within_limit"])
                self.assertEqual(measured["estimated_tokens"], 0)
                self.assertFalse(record["truncated"])
                self.assertEqual(record["removed_fraction"], 0)

    def test_word_caps_and_prefix_property_across_small_and_large_limits(self):
        text = "# Rules\n\n" + "\n".join(
            "- " + " ".join(f"word{i}_{j}" for j in range(13)) + "."
            for i in range(100))
        for cap in (1, 2, 3, 7, 11, 12, 20, 1200):
            with self.subTest(cap=cap):
                actual, record = truncate_skill(text, cap)
                self.assertTrue(actual)
                self.assertTrue(text.startswith(actual))
                self.assertLessEqual(len(actual.split()), cap)
                self.assertEqual(record["effective_words"], len(actual.split()))

    def test_invalid_types_and_limits_fail_clearly(self):
        for text in (None, {}, ["Read"], 5):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "string"):
                clean_skill(text)
        for cap in (0, -1, True, 1.5, "10"):
            for operation in (measure_skill, truncate_skill):
                with self.subTest(cap=cap, operation=operation), self.assertRaisesRegex(ValueError, "positive integer"):
                    operation("Read evidence.", cap)


if __name__ == "__main__":
    unittest.main()
