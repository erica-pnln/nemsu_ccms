import unittest

from app import analyze_complaint_text, rewrite_to_formal_text


class AIValidationTests(unittest.TestCase):
    def test_detects_vague_complaint(self):
        result = analyze_complaint_text('My teacher is bad.')
        self.assertFalse(result['is_valid'])
        self.assertTrue(any(issue['id'] == 'clarity' for issue in result['issues']))

    def test_accepts_detailed_formal_complaint(self):
        result = analyze_complaint_text(
            'On March 5, 2026, at 10:30 a.m. in Room 204, Teacher John Doe made inappropriate remarks '
            'during class, and I would like this matter to be reviewed by the administration.'
        )
        self.assertTrue(result['is_valid'], result)

    def test_rewrite_adds_punctuation_and_commas(self):
        rewritten = rewrite_to_formal_text('I was upset and the teacher ignored me and I felt disrespected')
        self.assertIn('.', rewritten)
        self.assertIn(',', rewritten)

    def test_rewrite_normalizes_contractions_and_control_chars(self):
        rewritten = rewrite_to_formal_text('Teacher John is inappropriate corrupt he always fail students he hate us this happen last week maybe monday I cant take it anymore\x01')
        self.assertIn("can't", rewritten)
        self.assertIn('.', rewritten)
        self.assertIn(',', rewritten)

    def test_rewrite_report_contains_required_sections(self):
        rewritten = rewrite_to_formal_text('Teacher John is inappropriate and corrupt, he always fail students.')
        self.assertIn('## Rewritten Complaint', rewritten)
        self.assertIn('## Issues Detected', rewritten)
        self.assertIn('## Missing Information', rewritten)
        self.assertIn('## Recommendation', rewritten)

    def test_analysis_returns_structured_report_sections(self):
        result = analyze_complaint_text('My teacher is bad and I want this fixed.')
        self.assertIn('rewritten_report', result)
        self.assertIn('rewritten_complaint', result)
        self.assertIn('issues_detected', result)
        self.assertIn('missing_information', result)
        self.assertIn('recommendation', result)


if __name__ == '__main__':
    unittest.main()
