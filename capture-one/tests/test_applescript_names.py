"""capture-one-brain.applescript: no variable may be named after an AppleScript word.

A variable called `rest` (or `first`, `last`, `result` ...) is a word AppleScript already owns, so
`set rest to {""}` fails at run time with -10006 "Can't set rest to ..." even though it compiles.
This reads the script as text, so it runs anywhere (no Capture One or osascript needed).

    python3 -m unittest discover -s capture-one/tests
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'capture-one-brain.applescript')

# Words AppleScript reads as its own (list and text properties, references, constants).
RESERVED = {
    'rest', 'first', 'last', 'middle', 'some', 'every', 'item', 'items', 'it', 'me', 'my', 'result',
    'beginning', 'end', 'front', 'back', 'text', 'word', 'words', 'character', 'characters',
    'paragraph', 'paragraphs', 'length', 'reverse', 'contents', 'class', 'id', 'name', 'list',
    'record', 'number', 'integer', 'real', 'string', 'date', 'file', 'alias', 'space', 'tab',
    'return', 'linefeed', 'quote', 'pi', 'true', 'false', 'missing', 'count', 'index', 'whose',
}

SET_NAME = re.compile(r'^\s*set\s+([A-Za-z_][A-Za-z0-9_]*)\s+to\b', re.MULTILINE)
REPEAT_NAME = re.compile(r'^\s*repeat\s+with\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:from|in)\b', re.MULTILINE)


def variable_names(source):
    """Every name the script sets or loops with, in order."""
    return SET_NAME.findall(source) + REPEAT_NAME.findall(source)


def reserved_names(source):
    """The names from variable_names() that AppleScript already owns."""
    return sorted({n for n in variable_names(source) if n.lower() in RESERVED})


class TestAppleScriptNames(unittest.TestCase):
    def test_the_script_uses_no_reserved_word_as_a_variable(self):
        with open(SCRIPT, encoding='utf-8') as f:
            self.assertEqual(reserved_names(f.read()), [])

    def test_rest_is_caught(self):
        self.assertEqual(reserved_names('\t\tset rest to {""}\n'), ['rest'])

    def test_a_longer_name_is_fine(self):
        self.assertEqual(reserved_names('set restCells to {""}\nset lastSeen to 1\n'), [])

    def test_loop_variables_count_too(self):
        self.assertEqual(reserved_names('repeat with item in vIds\nend repeat\n'), ['item'])
        self.assertEqual(reserved_names('repeat with i from 1 to 3\nend repeat\n'), [])

    def test_case_does_not_hide_it(self):
        self.assertEqual(reserved_names('set Result to 2\n'), ['Result'])

    def test_empty_script(self):
        self.assertEqual(reserved_names(''), [])

    def test_a_property_of_something_is_not_a_variable(self):
        # `set name of x to ...` changes a property; only a bare name is a variable.
        self.assertEqual(reserved_names('set name of theFile to "a"\n'), [])


if __name__ == '__main__':
    unittest.main()
