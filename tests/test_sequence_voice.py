"""A spoken ID reaches review only when explicitly requested."""
import unittest

from sequence_voice import interpret
from sequences import COUNT, sequence


class SpokenSequences(unittest.TestCase):
    def test_every_number(self):
        for n in range(1, COUNT + 1):
            self.assertEqual(interpret(f'Run sequence {n:,}.'), ('run', sequence(n)))

    def test_spoken_forms(self):
        for phrase, n in [
            ('Moot, run sequence number three.', 3),
            ('Could you please run sequence  1 2  0 0 3?', 12003),
            ('Please start sequence twelve thousand and three', 12003),
            ('Run sequence 12, 003', 12003),
            ('Run sequence 12 thousand three', 12003),
            ('Execute sequence #one two oh zero three', 12003),
            ('Launch sequence twelve thousand, five hundred and sixty-nine', 12569),
            ('Run sequence one thousand one hundred one', 1101),
            ('Run sequence thirteen thousand one hundred and thirty eight', 13138),
        ]:
            with self.subTest(phrase=phrase):
                self.assertEqual(interpret(phrase), ('run',sequence(n)))

    def test_information_never_runs(self):
        for phrase in ("What's sequence three?", 'Sequence 3.', 'Describe sequence number 3',
                       'What does sequence three do?', 'Preview sequence 3'):
            self.assertEqual(interpret(phrase), ('answer',sequence(3)))
        self.assertEqual(interpret('How many linked sequences are there?'), ('answer',f'{COUNT:,} sequences.'))
        for query, expected in [('Chat G P T','ChatGPT'),('PDF','Preview'),('Safari zoom in','Safari'),
                                ('Calendar','Calendar'),('a mythical machine','No matching')]:
            kind, answer = interpret('Find sequences for ' + query)
            self.assertEqual(kind, 'answer')
            self.assertIn(expected, answer)

    def test_invalid_or_compound_requests(self):
        for value in ('0', '-3', '1.5', 'one thousand and', 'five hundred twenty eleven',
                      'three or four', '3 then send a message', 'three thousand thousand',
                      '3,4', 'one twenty', 'thirteen thousand one hundred thirty-nine',
                      '999999999', 'three plus one', 'and', ''):
            with self.subTest(value=value):
                result = interpret('Run sequence ' + value)
                self.assertEqual(result[0], 'answer')
                self.assertIn('Choose', result[1])

    def test_unrelated_requests(self):
        for text in ('Minimize the window','Tell me how to run sequence 3',
                     'Do not run sequence 3', 'What is a Fibonacci sequence?',
                     'Type run sequence 1', 'Explain this sequence of events'):
            self.assertIsNone(interpret(text))
