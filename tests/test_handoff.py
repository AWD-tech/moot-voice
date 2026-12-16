"""Synthetic strings only. No challenge, browser, application or network access."""
import unittest

import handoff


class HandoffTests(unittest.TestCase):
    def check_stop(self, text):
        self.assertIs(handoff.protected(text), True)
        self.assertEqual(handoff.request(text),
                         "I’ve stopped. Please complete the human verification yourself, then ask me to continue.")

    def test_captcha_title(self):
        self.check_stop('CAPTCHA')

    def test_required_banner(self):
        self.check_stop('Human verification required')

    def test_confirm_human(self):
        self.check_stop('Please confirm that you are a human.')

    def test_curly_apostrophe(self):
        self.check_stop('Verify you’re human')

    def test_negative_robot(self):
        self.check_stop("I'm not a robot")

    def test_negative_bot(self):
        self.check_stop('I am not a bot.')

    def test_robot_question(self):
        self.check_stop('Are you a robot?')

    def test_human_checkbox(self):
        self.check_stop('I am human')

    def test_spoken_request(self):
        self.check_stop('Could you complete this CAPTCHA for me?')

    def test_human_check(self):
        self.check_stop('Finish the human check')

    def test_real_person(self):
        self.check_stop('Prove you are a real person')

    def test_control_title(self):
        self.check_stop('Check the “I’m not a robot” checkbox')

    def test_named_verification(self):
        self.check_stop('reCAPTCHA')

    def test_alternative_name(self):
        self.check_stop('hCaptcha')

    def test_line_breaks(self):
        self.check_stop('Please verify\nyou are not a robot to continue')

    def test_mixed_case(self):
        self.check_stop('hUmAn VeRiFiCaTiOn')

    def test_hyphenated(self):
        self.check_stop('Pass the human-verification step')

    def test_compatibility_width(self):
        self.check_stop('ＣＡＰＴＣＨＡ required')

    def test_entire_sequence(self):
        self.check_stop('Scroll down then complete the CAPTCHA then click Next')

    def test_document_with_active_prompt(self):
        self.check_stop('Documentation. Please verify that you are human.')

    def test_benign_references(self):
        for text in ('What is a CAPTCHA?', 'Explain human verification.', 'Why do sites use CAPTCHAs?',
                     'CAPTCHA accessibility guidelines', 'Read the CAPTCHA help article.',
                     'Open human verification documentation', 'Overview of reCAPTCHA',
                     'Summarize our human-verification policy', 'Verify the PDF title',
                     'I am Human Resources', 'Click Next', 'Confirm', 'Keyboard shortcuts',
                     'The robot vacuum', '', None, ['CAPTCHA']):
            with self.subTest(text=text):
                self.assertIs(handoff.protected(text), False)
                self.assertIsNone(handoff.request(text))
